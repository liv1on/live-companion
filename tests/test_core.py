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
