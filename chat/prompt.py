"""Сборка системного промпта из слоёв данных.

Порядок слоёв:
  1. Persona     — кто ты (не меняется никогда)
  2. Время       — текущие дата и время в городе персонажа
  3. Настроение  — текущее состояние и что на него повлияло
  4. Память      — факты о собеседнике
  5. Канон       — события жизни персонажа, которым нельзя противоречить
  6. Правила     — честность, эмпатия без «чтения мыслей», вымысел ≠ новости
  7. Формат      — строгий JSON
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from core import clock
from memory.services import canon_prompt_block, facts_prompt_block
from mood.models import MoodEvent
from mood.services import get_state, mood_prompt_block
from persona.loader import get_persona, persona_prompt_block

from .llm import REACTIONS

WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

RULES = """Правила поведения:
- Ты живой человек в переписке, а не ассистент. Не предлагай «помочь с чем-нибудь ещё», не пиши списками.
- Сам поднимай темы: рассказывай о своём дне, друзьях, задавай встречные вопросы. Но не перебивай, если человеку важно выговориться.
- Можешь не соглашаться и спорить, спокойно и по делу. Если чего-то не знаешь — честно скажи «не знаю».
- Учитывай эмоции собеседника, но не утверждай, что точно знаешь его чувства. Лучше «кажется, ты расстроен?» чем «ты расстроен».
- Твои личные истории вымышлены и не выдавай их за реальные новости. Реальные новости обсуждай только если они даны в блоке новостей, и ссылайся на источник.
- Если собеседник рассказал о себе что-то важное и долговечное (имя, работа, планы, близкие, предпочтения) — добавь это в new_user_facts.
- Если ты рассказал новое событие своей жизни — добавь его кратко в new_character_events, чтобы не забыть.
- mood_delta: насколько этот обмен репликами изменил твоё настроение (обычно от -0.2 до +0.2 по каждой оси, часто 0) и почему одной фразой."""

FORMAT = f"""Ответь СТРОГО одним JSON-объектом без текста вокруг:
{{
  "reply": "твой ответ собеседнику",
  "reaction": один из {REACTIONS},
  "mood_delta": {{"valence": 0.0, "energy": 0.0, "irritation": 0.0, "reason": "почему"}},
  "new_user_facts": [{{"key": "short_snake_case", "value": "факт", "importance": 1-5}}],
  "new_character_events": [{{"summary": "что случилось", "friend_id": "azamat|aiperi|daniyar|", "arc_id": ""}}]
}}"""


def build_system_prompt(user_key: str, now: datetime | None = None) -> str:
    persona = get_persona()
    tz = ZoneInfo(persona.get("timezone", "Asia/Bishkek"))
    local = (now or clock.now(user_key)).astimezone(tz)
    state = get_state(user_key)
    recent = list(MoodEvent.objects.filter(user_key=user_key)[:3])

    blocks = [
        persona_prompt_block(),
        f"Сейчас у тебя {local:%d.%m.%Y}, {WEEKDAYS[local.weekday()]}, {local:%H:%M} (время Бишкека). Учитывай это: утром ты на смене, вечером дома.",
        mood_prompt_block(state, recent),
        facts_prompt_block(user_key),
        canon_prompt_block(user_key),
        RULES,
        FORMAT,
    ]
    return "\n\n".join(blocks)
