"""Жизнь персонажа между разговорами.

Когда собеседник открывает чат после паузы, бэкенд:
  1. считает, сколько времени прошло (по SimClock, с учётом перемотки);
  2. продвигает 1–2 сюжетные линии: LLM придумывает следующий шаг,
     опираясь на предысторию сюжета и весь канон — так новые события
     не противоречат старым;
  3. каждый шаг сохраняется как CharacterEvent и меняет настроение
     (источник life_event, с причиной);
  4. персонаж пишет первым (opener): делится новостью из жизни или
     спрашивает о том, что собеседник рассказывал раньше.
"""
import json
import logging
import re

from pydantic import BaseModel, ValidationError

from chat.llm import LLMError, get_client, parse_reply
from chat.models import Message
from chat.prompt import build_system_prompt
from core import clock
from memory.models import CharacterEvent
from memory.services import add_character_event, canon_prompt_block
from mood.models import MoodEvent
from mood.services import apply_delta
from persona.loader import get_persona, persona_prompt_block
from style.services import opener_threshold_hours

from .models import StoryArc

log = logging.getLogger(__name__)

STEP_EVERY_HOURS = 8      # пауза, после которой в жизни персонажа что-то происходит
# Пауза, после которой персонаж пишет первым, зависит от параметра initiative (style).
MAX_STEPS_PER_VISIT = 2
MAX_STEPS_PER_ARC = 5     # после этого сюжет завершается


class StoryStep(BaseModel):
    summary: str
    mood_valence: float = 0.0
    mood_energy: float = 0.0
    mood_irritation: float = 0.0
    mood_reason: str = ""
    finished: bool = False


def ensure_arcs(user_key: str) -> None:
    if StoryArc.objects.filter(user_key=user_key).exists():
        return
    for a in get_persona().get("story_arcs", []):
        StoryArc.objects.create(user_key=user_key, arc_id=a["id"], title=a["title"],
                                friend_id=a.get("friend") or "", premise=a["premise"].strip())


def _story_prompt(user_key: str, arc: StoryArc, hours: float) -> str:
    arc_events = CharacterEvent.objects.filter(user_key=user_key, arc_id=arc.arc_id).order_by("happened_at")
    history = "\n".join(f"- {e.happened_at:%d.%m}: {e.summary}" for e in arc_events) or "- (пока ничего)"
    last = arc.step + 1 >= MAX_STEPS_PER_ARC
    return f"""ЗАДАЧА: STORY_STEP
{persona_prompt_block()}

Сюжет «{arc.title}». Завязка: {arc.premise}
Что уже было в этом сюжете:
{history}

{canon_prompt_block(user_key)}

С прошлого раза прошло около {round(hours)} ч. Придумай ОДИН следующий небольшой, бытовой и правдоподобный шаг
этого сюжета, который случился за это время. Он не должен противоречить ничему из написанного выше.
Если что-то меняется (например, решение друга) — в summary должна быть понятна причина.
{"Это последний шаг: доведи сюжет до развязки и поставь finished=true." if last else "Сюжет должен развиваться постепенно."}
Опиши от третьего лица, 1–2 предложения. Оцени, как это повлияло на настроение Айдара (от -0.3 до 0.3).

Ответь СТРОГО JSON:
{{"summary": "...", "mood_valence": 0.0, "mood_energy": 0.0, "mood_irritation": 0.0,
 "mood_reason": "коротко почему", "finished": false}}"""


def _parse_step(raw: str) -> StoryStep | None:
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        return StoryStep.model_validate(json.loads(m.group(0)))
    except (json.JSONDecodeError, ValidationError):
        return None


def advance_arc(user_key: str, arc: StoryArc, hours: float) -> CharacterEvent | None:
    raw = get_client().complete(_story_prompt(user_key, arc, hours),
                                [{"role": "user", "text": f"Продолжи сюжет {arc.arc_id}"}])
    step = _parse_step(raw)
    if not step:
        log.warning("Не удалось разобрать шаг сюжета %s: %s", arc.arc_id, raw[:200])
        return None

    event = add_character_event(user_key, step.summary, arc.friend_id, arc.arc_id, told_to_user=False)
    apply_delta(user_key,
                {"valence": step.mood_valence, "energy": step.mood_energy,
                 "irritation": step.mood_irritation},
                reason=step.mood_reason or step.summary, source=MoodEvent.Source.LIFE_EVENT)
    arc.step += 1
    arc.last_advanced_at = clock.now(user_key)
    if step.finished or arc.step >= MAX_STEPS_PER_ARC:
        arc.status = StoryArc.Status.FINISHED
    arc.save()
    return event


def live_between_visits(user_key: str, hours: float) -> list[CharacterEvent]:
    """Продвигает сюжеты в зависимости от длины паузы. Сбой LLM не ломает открытие чата."""
    n_steps = min(MAX_STEPS_PER_VISIT, int(hours // STEP_EVERY_HOURS))
    arcs = list(StoryArc.objects.filter(user_key=user_key, status=StoryArc.Status.ACTIVE)
                .order_by("last_advanced_at", "id")[:n_steps])
    events = []
    for arc in arcs:
        try:
            ev = advance_arc(user_key, arc, hours)
        except LLMError as e:
            log.warning("Сюжет %s не продвинут: %s", arc.arc_id, e)
            break
        if ev:
            events.append(ev)
    return events


def _opener_task(user_key: str, hours: float | None) -> str:
    untold = CharacterEvent.objects.filter(user_key=user_key, told_to_user=False)
    if hours is None:
        situation = ("Это ваш самый первый разговор. Напиши первым: коротко представься "
                     "по-человечески и задай вопрос, чтобы познакомиться.")
    else:
        situation = f"Собеседник не писал около {round(hours)} ч. Напиши первым."
    news = "\n".join(f"- {e.summary}" for e in untold) or "- ничего особенного"
    return f"""ЗАДАЧА: OPENER
{situation}
Что у тебя нового (ещё не рассказывал):
{news}
Выбери ОДНО: поделись самым интересным из нового ИЛИ спроси о том, что собеседник рассказывал раньше
(особенно о его планах и событиях — как прошло?). Поздоровайся с учётом времени суток. 1–3 коротких предложения.
Ответ — в обычном JSON-формате, mood_delta обычно нулевой."""


def write_opener(user_key: str, hours: float | None) -> Message | None:
    system = build_system_prompt(user_key) + "\n\n" + _opener_task(user_key, hours)
    history = [{"role": m.role, "text": m.text}
               for m in reversed(Message.objects.filter(user_key=user_key).order_by("-id")[:10])]
    history.append({"role": "user", "text": "(собеседник открыл чат и пока молчит)"})
    try:
        data = parse_reply(get_client().complete(system, history))
    except LLMError as e:
        log.warning("Opener не сгенерирован: %s", e)
        return None
    msg = Message.objects.create(user_key=user_key, role=Message.Role.CHARACTER, text=data.reply,
                                 reaction=data.reaction, initiative=True)
    # Считаем, что всё новое персонаж «держит в голове» для этого разговора.
    CharacterEvent.objects.filter(user_key=user_key, told_to_user=False).update(told_to_user=True)
    return msg


def open_session(user_key: str) -> dict:
    ensure_arcs(user_key)
    hours = clock.hours_since_last_seen(user_key)
    events = live_between_visits(user_key, hours) if hours else []
    opener = None
    if hours is None or hours >= opener_threshold_hours(user_key):
        opener = write_opener(user_key, hours)
    clock.touch(user_key)
    return {"hours_away": hours, "events": events, "opener": opener}
