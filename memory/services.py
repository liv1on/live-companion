"""Работа с памятью: сохранение фактов о собеседнике и канона событий персонажа."""
from core import clock

from .models import CharacterEvent, UserFact

MAX_FACTS_IN_PROMPT = 25
MAX_EVENTS_IN_PROMPT = 15


def upsert_fact(user_key: str, key: str, value: str, importance: int = 3, message=None) -> UserFact:
    key = key.strip().lower().replace(" ", "_")[:64]
    importance = max(1, min(5, int(importance or 3)))
    fact, _ = UserFact.objects.update_or_create(
        user_key=user_key,
        key=key,
        defaults={"value": value.strip()[:500], "importance": importance, "source_message": message},
    )
    return fact


def add_character_event(user_key: str, summary: str, friend_id: str = "", arc_id: str = "",
                        told_to_user: bool = True) -> CharacterEvent:
    return CharacterEvent.objects.create(
        user_key=user_key,
        summary=summary.strip()[:500],
        friend_id=friend_id or "",
        arc_id=arc_id or "",
        happened_at=clock.now(user_key),
        told_to_user=told_to_user,
    )


def facts_prompt_block(user_key: str) -> str:
    facts = list(UserFact.objects.filter(user_key=user_key)[:MAX_FACTS_IN_PROMPT])
    if not facts:
        return "Ты пока ничего не знаешь о собеседнике. Можно аккуратно познакомиться."
    lines = ["Что ты знаешь о собеседнике (сам он это рассказывал):"]
    for f in facts:
        lines.append(f"- {f.key}: {f.value} (дата: {f.updated_at:%d.%m.%Y})")
    return "\n".join(lines)


def canon_prompt_block(user_key: str) -> str:
    events = list(CharacterEvent.objects.filter(user_key=user_key)[:MAX_EVENTS_IN_PROMPT])
    if not events:
        return "Канон пока пуст: ты ещё ничего не рассказывал о своей жизни этому собеседнику."
    lines = ["Канон — события твоей жизни, которые уже произошли (от новых к старым). "
             "Не противоречь им; если что-то изменилось, объясни почему:"]
    for e in events:
        mark = "" if e.told_to_user else " [ещё не рассказал собеседнику — можешь рассказать к слову]"
        lines.append(f"- {e.happened_at:%d.%m.%Y}: {e.summary}{mark}")
    return "\n".join(lines)
