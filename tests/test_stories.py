import pytest
from django.test import Client

from chat.models import Message
from memory.models import CharacterEvent, UserFact
from mood.models import MoodEvent
from stories.models import StoryArc

pytestmark = pytest.mark.django_db
U = "story-user"


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")


def open_chat(c):
    return c.post("/api/session/open", {"user_key": U}, content_type="application/json").json()


def skip(c, hours):
    return c.post("/api/debug/skip", {"user_key": U, "hours": hours}, content_type="application/json")


def test_first_visit_character_writes_first():
    res = open_chat(Client())
    assert res["hours_away"] is None
    assert res["opener"]["initiative"] is True
    assert StoryArc.objects.filter(user_key=U).count() == 3
    assert res["events"] == []  # в первый визит жизнь ещё не «прошла»


def test_short_pause_nothing_happens(settings):
    settings.DEBUG = True
    c = Client()
    open_chat(c)
    skip(c, 1)
    res = open_chat(c)
    assert res["events"] == [] and res["opener"] is None


def test_day_later_stories_advance_and_change_mood(settings):
    settings.DEBUG = True
    c = Client()
    open_chat(c)
    skip(c, 24)
    res = open_chat(c)

    assert len(res["events"]) == 2  # 24 ч → 2 шага (лимит за визит)
    assert CharacterEvent.objects.filter(user_key=U).count() == 2
    assert MoodEvent.objects.filter(source="life_event").count() == 2  # событие → настроение
    assert res["opener"] is not None
    # после opener-а новые события считаются рассказанными
    assert not CharacterEvent.objects.filter(user_key=U, told_to_user=False).exists()


def test_arc_continues_from_canon_and_finishes(settings):
    settings.DEBUG = True
    c = Client()
    open_chat(c)
    for _ in range(4):
        skip(c, 30)
        open_chat(c)
    arc = StoryArc.objects.get(user_key=U, arc_id="azamat_seoul")
    events = list(CharacterEvent.objects.filter(user_key=U, arc_id="azamat_seoul")
                  .order_by("happened_at").values_list("summary", flat=True))
    # второй шаг строится на первом, а не повторяет его
    assert events[0].startswith("Азамат сказал") and "оффер" in events[1]
    assert arc.status == StoryArc.Status.FINISHED


def test_remembered_fact_is_in_opener_prompt(settings, monkeypatch):
    settings.DEBUG = True
    c = Client()
    open_chat(c)
    c.post("/api/chat", {"user_key": U, "text": "меня зовут Санжар"}, content_type="application/json")
    assert UserFact.objects.filter(user_key=U, key="name").exists()

    seen = {}
    from chat import llm
    original = llm.MockClient.complete

    def spy(self, system, messages):
        if "ЗАДАЧА: OPENER" in system:
            seen["system"] = system
        return original(self, system, messages)

    monkeypatch.setattr(llm.MockClient, "complete", spy)
    skip(c, 10)
    open_chat(c)
    assert "name: Санжар" in seen["system"]


def test_llm_failure_on_open_does_not_break(settings, monkeypatch):
    settings.DEBUG = True
    from chat import llm

    def boom(self, s, m):
        raise llm.LLMError("down")

    c = Client()
    open_chat(c)
    skip(c, 24)
    monkeypatch.setattr(llm.MockClient, "complete", boom)
    r = c.post("/api/session/open", {"user_key": U}, content_type="application/json")
    assert r.status_code == 200 and r.json()["opener"] is None
    assert Message.objects.filter(user_key=U).count() == 1  # старая переписка на месте


def test_skip_disabled_without_debug(settings):
    settings.DEBUG = False
    assert skip(Client(), 24).status_code == 404
