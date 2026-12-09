import httpx
import pytest
from django.core.cache import cache
from django.test import Client

from chat.models import Message
from chat.prompt import build_system_prompt
from news import services as news_service
from news.models import NewsItem
from style import services as style
from style.models import StyleChange

pytestmark = pytest.mark.django_db
U = "ns-user"

RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<item><title>В Бишкеке открыли новый &lt;b&gt;сквер&lt;/b&gt;</title><link>https://example.kg/1</link>
<description><![CDATA[<p>Сквер на Чуй открыли после ремонта.</p>]]></description>
<pubDate>Wed, 09 Dec 2026 10:00:00 +0600</pubDate></item>
<item><title>Без ссылки</title></item>
</channel></rss>"""


@pytest.fixture(autouse=True)
def setup(monkeypatch, settings):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    settings.NEWS_FEEDS = [("Тест-СМИ", "https://example.kg/rss"), ("Сломанное СМИ", "https://down.kg/rss")]
    cache.clear()

    def fake_get(url, **kw):
        if "down" in url:
            raise httpx.ConnectError("нет связи")
        return httpx.Response(200, text=RSS, request=httpx.Request("GET", url))

    monkeypatch.setattr(news_service.httpx, "get", fake_get)


def post(c, text, **extra):
    return c.post("/api/chat", {"user_key": U, "text": text, **extra}, content_type="application/json")


# ---------- новости ----------

def test_rss_parsed_cleaned_and_broken_feed_tolerated():
    stats = news_service.refresh(force=True)
    assert "ошибка" in stats["Сломанное СМИ"]
    item = NewsItem.objects.get()
    assert item.title == "В Бишкеке открыли новый сквер" and item.source == "Тест-СМИ"
    assert item.summary == "Сквер на Чуй открыли после ремонта."


def test_refresh_is_cached():
    news_service.refresh()
    assert news_service.refresh() == {"skipped": True}


def test_news_question_gives_reply_with_source():
    r = post(Client(), "Что нового в Бишкеке? Есть новости?")
    reply = r.json()["reply"]
    assert reply["news"][0]["url"] == "https://example.kg/1"
    assert reply["news"][0]["source"] == "Тест-СМИ"


def test_discuss_specific_news_from_ui():
    news_service.refresh(force=True)
    n = NewsItem.objects.get()
    r = post(Client(), "Что думаешь?", news_id=n.id)
    assert r.json()["user_message"]["about_news"]["id"] == n.id
    assert r.json()["reply"]["news"][0]["id"] == n.id


def test_news_not_in_prompt_for_ordinary_message():
    assert "РЕАЛЬНЫЕ НОВОСТИ (проверяемые" not in build_system_prompt(U)


def test_model_cannot_cite_news_it_was_not_shown(monkeypatch):
    from chat import llm
    monkeypatch.setattr(llm.MockClient, "complete",
                        lambda self, s, m: '{"reply": "вот", "news_refs": [999]}')
    r = post(Client(), "привет")
    assert r.json()["reply"]["news"] == []


def test_no_news_available_character_is_honest(settings):
    settings.NEWS_FEEDS = [("Сломанное СМИ", "https://down.kg/rss")]
    prompt = news_service.news_prompt_block([])
    assert "честно скажи" in prompt
    r = post(Client(), "какие новости?")
    assert r.status_code == 200 and r.json()["reply"]["news"] == []


# ---------- стиль ----------

def test_feedback_makes_replies_shorter_and_is_logged():
    before = style.get_settings(U).verbosity
    post(Client(), "пиши, пожалуйста, короче")
    s = style.get_settings(U)
    assert s.verbosity == pytest.approx(before - style.FEEDBACK_STEP)
    ch = StyleChange.objects.get(param="verbosity")
    assert ch.source == "feedback" and "короче" in ch.reason
    assert "очень коротко" in build_system_prompt(U) or "2–4" in build_system_prompt(U)


def test_feedback_cannot_erase_personality():
    for _ in range(10):
        style.apply_feedback(U, "humor", -1, "без шуток")
    assert style.get_settings(U).humor == style.LIMITS["humor"][0]  # нижняя граница, не ноль


def test_manual_values_are_clamped_and_reset_works():
    c = Client()
    r = c.patch("/api/style", {"user_key": U, "params": {"verbosity": 5, "topic:news": -0.8}},
                content_type="application/json").json()
    assert r["params"]["verbosity"] == style.LIMITS["verbosity"][1]
    assert r["topics"]["news"]["weight"] == -0.8
    assert "НЕ интересны темы: новости" in build_system_prompt(U)

    r = c.post("/api/style/reset", {"user_key": U}, content_type="application/json").json()
    assert r["params"] == {k: v for k, v in style.defaults().items()}
    assert r["topics"]["news"]["weight"] == 0
    assert r["log"][0]["source"] == "reset"


def test_initiative_changes_when_character_writes_first():
    style.set_param(U, "initiative", 0.9, "t", "manual")
    high = style.opener_threshold_hours(U)
    style.set_param(U, "initiative", 0.2, "t", "manual")
    assert style.opener_threshold_hours(U) > high


def test_api_mood_values_are_rounded():
    r = post(Client(), "ха, смешно")
    assert r.json()["mood"]["valence"] == round(r.json()["mood"]["valence"], 2)
    assert Message.objects.count() == 2


def test_news_id_written_in_text_becomes_source_and_is_removed(monkeypatch):
    news_service.refresh(force=True)
    n = NewsItem.objects.get()
    from chat import llm
    monkeypatch.setattr(llm.MockClient, "complete",
                        lambda self, s, m: '{"reply": "Пишут, что открыли сквер [%d]. А у тебя как?", '
                                           '"news_refs": []}' % n.id)
    r = post(Client(), "какие новости?").json()["reply"]
    assert r["text"] == "Пишут, что открыли сквер. А у тебя как?"
    assert r["news"][0]["id"] == n.id


def test_unknown_id_in_text_is_not_attached():
    from chat.services import extract_news_refs
    text, ids = extract_news_refs("Новость [5] и [7].", [], {5})
    assert ids == [5] and text == "Новость и [7]."


def test_retold_news_without_id_is_matched_by_words():
    from types import SimpleNamespace as N
    from chat.services import match_news_by_text
    news = [N(id=1, title="В Бишкеке завершилось первенство по боксу среди юниоров"),
            N(id=2, title="Цифровыми медуслугами воспользовались более 3 млн раз"),
            N(id=3, title="Курс доллара вырос")]
    reply = ("Да тут городское первенство по боксу среди юниоров закончилось. А ещё пишут, что "
             "цифровыми медуслугами народ уже больше трёх миллионов раз воспользовался.")
    assert match_news_by_text(reply, news) == [1, 2]


def test_calm_reaction_upgraded_from_mood_shift():
    from chat.llm import MoodDelta
    from chat.services import infer_reaction
    assert infer_reaction("calm", MoodDelta(valence=0.15)) == "happy"
    assert infer_reaction("calm", MoodDelta(irritation=0.2)) == "annoyed"
    assert infer_reaction("calm", MoodDelta(valence=-0.2)) == "sad"
    assert infer_reaction("calm", MoodDelta()) == "calm"
    assert infer_reaction("laugh", MoodDelta(valence=-0.5)) == "laugh"  # явную реакцию не трогаем


def test_praise_shows_happy_even_if_model_says_calm(monkeypatch):
    from chat import llm
    monkeypatch.setattr(llm.MockClient, "complete", lambda self, s, m:
                        '{"reply": "Ой-бой, засмущал", "reaction": "calm", '
                        '"mood_delta": {"valence": 0.15, "reason": "похвалили"}}')
    r = post(Client(), "ты такой талантливый").json()
    assert r["reply"]["reaction"] == "happy"


@pytest.mark.parametrize("text,reaction", [
    ("ты тупой", "annoyed"), ("отстань от меня", "annoyed"),
    ("ты такой талантливый", "happy"), ("спасибо, друг", "happy"),
    ("ахахах", "laugh"), ("меня уволили сегодня", "sad"),
    ("ого, серьёзно?", "surprised"), ("ок", None),
])
def test_tone_detector(text, reaction):
    from chat.emotion import detect
    assert detect(text).reaction == reaction


def test_rudeness_always_reacts_and_shifts_mood(monkeypatch):
    from chat import llm
    from mood.models import MoodEvent
    monkeypatch.setattr(llm.MockClient, "complete", lambda self, s, m:
                        '{"reply": "Ну ладно.", "reaction": "calm", "mood_delta": {}}')
    r = post(Client(), "ты дурак").json()
    assert r["reply"]["reaction"] == "annoyed"
    ev = MoodEvent.objects.get()
    assert ev.d_irritation == pytest.approx(0.15) and ev.reason == "собеседник нагрубил"


def test_model_reaction_kept_when_expressive(monkeypatch):
    from chat import llm
    monkeypatch.setattr(llm.MockClient, "complete", lambda self, s, m:
                        '{"reply": "Ха, подкол засчитан", "reaction": "laugh", '
                        '"mood_delta": {"irritation": 0.3, "reason": "подкол"}}')
    r = post(Client(), "ты дурак").json()
    assert r["reply"]["reaction"] == "laugh"  # модель решила, что это шутка — уважаем
