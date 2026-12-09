from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from chat.models import Message
from chat.prompt import build_system_prompt
from memory.models import UserFact
from mood.models import MoodEvent, MoodState
from mood.services import MAX_DELTA_PER_EVENT, apply_delta, baseline, get_state

pytestmark = pytest.mark.django_db
U = "test-user"


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")


def post(client, text):
    return client.post("/api/chat", {"user_key": U, "text": text}, content_type="application/json")


def test_mood_starts_at_baseline():
    s = get_state(U)
    assert s.valence == baseline()["valence"]


def test_mood_delta_is_clamped_and_logged():
    before = get_state(U).valence
    ev = apply_delta(U, {"valence": 5}, reason="огромная радость")
    assert ev.d_valence == MAX_DELTA_PER_EVENT
    assert get_state(U).valence == pytest.approx(before + MAX_DELTA_PER_EVENT)
    assert MoodEvent.objects.get().reason == "огромная радость"


def test_mood_decays_back_to_baseline():
    apply_delta(U, {"irritation": 0.3}, reason="нагрубили")
    s = MoodState.objects.get(user_key=U)
    s.updated_at = timezone.now() - timedelta(hours=6)  # один период полураспада
    s.save()
    assert get_state(U).irritation == pytest.approx(0.15, abs=0.01)


def test_fact_is_remembered_and_used_in_prompt():
    r = post(Client(), "Привет, меня зовут Санжар")
    assert r.status_code == 200
    assert UserFact.objects.get(user_key=U, key="name").value == "Санжар"
    assert "name: Санжар" in build_system_prompt(U)


def test_rudeness_changes_mood_with_reason():
    post(Client(), "ты тупой")
    ev = MoodEvent.objects.get()
    assert ev.d_irritation > 0 and "нагрубил" in ev.reason


def test_service_failure_keeps_message_and_retry_works(monkeypatch):
    c = Client()
    r = post(c, "проверка сбой")
    assert r.status_code == 503
    msg = Message.objects.get()
    assert msg.status == Message.Status.ERROR  # сообщение не пропало

    # «сервис восстановился»: подменяем текст на обычный и повторяем
    msg.text = "привет"
    msg.save()
    r = c.post(f"/api/messages/{msg.id}/retry?user_key={U}")
    assert r.status_code == 200
    msg.refresh_from_db()
    assert msg.status == Message.Status.DONE
    assert Message.objects.filter(role=Message.Role.CHARACTER).count() == 1


def test_broken_json_from_llm_becomes_plain_reply(monkeypatch):
    from chat import llm
    monkeypatch.setattr(llm.MockClient, "complete", lambda self, s, m: "просто текст без json")
    r = post(Client(), "привет")
    assert r.json()["reply"]["text"] == "просто текст без json"


def test_gemini_client_request_and_missing_key(monkeypatch):
    import httpx
    from chat import llm

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(llm.LLMError):
        llm.get_client()

    monkeypatch.setenv("GEMINI_API_KEY", "k")
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, auth=headers["Authorization"], model=json["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"reply": "ок"}'}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    out = llm.get_client().complete("sys", [{"role": "user", "text": "hi"}])
    assert "generativelanguage.googleapis.com" in sent["url"] and sent["auth"] == "Bearer k"
    assert llm.parse_reply(out).reply == "ок"


def test_missing_key_gives_503_not_crash(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    r = post(Client(), "привет")
    assert r.status_code == 503
    assert Message.objects.get().status == Message.Status.ERROR


def test_unknown_provider_is_explicit_error(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemeni")
    r = post(Client(), "привет")
    assert r.status_code == 503
    assert "Неизвестный LLM_PROVIDER" in Message.objects.get().error


def test_health_shows_provider_without_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    d = Client().get("/api/health").json()["llm"]
    assert d["provider"] == "gemini" and d["key_set"] is True
    assert "secret" not in str(d)


def _gemini_with(monkeypatch, responses):
    import httpx
    from chat import llm
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("LLM_RETRY_DELAY", "0")
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(json["model"])
        code, body = responses.pop(0)
        return httpx.Response(code, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    return llm, calls


OK = (200, {"choices": [{"message": {"content": '{"reply": "ок"}'}}]})
BUSY = (503, {"error": {"message": "high demand"}})


def test_overload_is_retried(monkeypatch):
    llm, calls = _gemini_with(monkeypatch, [BUSY, OK])
    assert llm.parse_reply(llm.get_client().complete("s", [{"role": "user", "text": "x"}])).reply == "ок"
    assert len(calls) == 2


def test_fallback_model_used_after_retries(monkeypatch):
    llm, calls = _gemini_with(monkeypatch, [BUSY, BUSY, BUSY, OK])
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "backup-model")
    llm.get_client().complete("s", [{"role": "user", "text": "x"}])
    assert calls[-1] == "backup-model"


def test_bad_key_is_not_retried(monkeypatch):
    llm, calls = _gemini_with(monkeypatch, [(400, {"error": "bad key"}), OK])
    with pytest.raises(llm.LLMError):
        llm.get_client().complete("s", [{"role": "user", "text": "x"}])
    assert len(calls) == 1


def test_index_page_served():
    r = Client().get("/")
    assert r.status_code == 200
    html = r.content.decode()
    assert "web/app.js" in html and "Айдар" in html


def test_emotions_gallery():
    r = Client().get("/emotions/")
    assert r.status_code == 200 and "Эмоции Айдара" in r.content.decode()


def test_full_reset_command_and_api(settings):
    from django.core.management import call_command
    from core.services import reset_user
    from memory.models import UserFact
    settings.DEBUG = True
    post(Client(), "меня зовут Санжар")
    post(Client(), "ты тупой")
    assert UserFact.objects.exists() and MoodEvent.objects.exists()
    r = Client().post("/api/debug/reset", {"user_key": U}, content_type="application/json")
    assert r.status_code == 200
    assert not Message.objects.exists() and not UserFact.objects.exists() and not MoodEvent.objects.exists()
    post(Client(), "привет")
    call_command("reset_companion", "--all")
    assert not Message.objects.exists()


def test_sample_news_offline(settings):
    from django.core.management import call_command
    from news.models import NewsItem
    settings.NEWS_OFFLINE = True
    call_command("load_sample_news")
    assert NewsItem.objects.filter(title__startswith="ПРИМЕР").count() == 3
    r = post(Client(), "какие новости?")
    assert r.json()["reply"]["news"]  # mock ссылается на первую показанную новость
