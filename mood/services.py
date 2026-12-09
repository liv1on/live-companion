"""Логика настроения: применение изменений, затухание к базе, описание для промпта."""
from datetime import datetime

from django.utils import timezone

from persona.loader import get_persona

from .models import MoodEvent, MoodState

# Одно сообщение не может сдвинуть ось сильнее этого значения —
# настроение меняется постепенно, а не скачет от одной фразы.
MAX_DELTA_PER_EVENT = 0.3
# За сколько часов отклонение от базового настроения уменьшается вдвое.
HALF_LIFE_HOURS = 6.0

RANGES = {"valence": (-1.0, 1.0), "energy": (-1.0, 1.0), "irritation": (0.0, 1.0)}


def _clamp(axis: str, value: float) -> float:
    lo, hi = RANGES[axis]
    return max(lo, min(hi, value))


def baseline() -> dict:
    return dict(get_persona()["baseline_mood"])


def get_state(user_key: str, now: datetime | None = None) -> MoodState:
    """Возвращает настроение, предварительно применив затухание к базе."""
    now = now or timezone.now()
    base = baseline()
    state, created = MoodState.objects.get_or_create(
        user_key=user_key, defaults={**base, "updated_at": now}
    )
    if not created:
        _decay(state, base, now)
    return state


def _decay(state: MoodState, base: dict, now: datetime) -> None:
    hours = max(0.0, (now - state.updated_at).total_seconds() / 3600)
    if hours < 0.05:
        return
    k = 0.5 ** (hours / HALF_LIFE_HOURS)
    for axis in RANGES:
        cur = getattr(state, axis)
        setattr(state, axis, base[axis] + (cur - base[axis]) * k)
    state.updated_at = now
    state.save()


def apply_delta(
    user_key: str,
    delta: dict,
    reason: str,
    source: str = MoodEvent.Source.CONVERSATION,
    message=None,
) -> MoodEvent | None:
    """Применяет изменение настроения и пишет его в журнал с причиной."""
    clipped = {
        axis: max(-MAX_DELTA_PER_EVENT, min(MAX_DELTA_PER_EVENT, float(delta.get(axis) or 0.0)))
        for axis in RANGES
    }
    if all(abs(v) < 1e-3 for v in clipped.values()):
        return None

    state = get_state(user_key)
    for axis, d in clipped.items():
        setattr(state, axis, _clamp(axis, getattr(state, axis) + d))
    state.updated_at = timezone.now()
    state.save()

    return MoodEvent.objects.create(
        user_key=user_key,
        source=source,
        reason=reason[:300] or "без причины",
        d_valence=clipped["valence"],
        d_energy=clipped["energy"],
        d_irritation=clipped["irritation"],
        valence_after=state.valence,
        energy_after=state.energy,
        irritation_after=state.irritation,
        message=message,
    )


def describe(state: MoodState) -> str:
    """Человеческое описание настроения для промпта и интерфейса."""
    v, e, i = state.valence, state.energy, state.irritation
    parts = []
    if v > 0.5:
        parts.append("в отличном настроении")
    elif v > 0.15:
        parts.append("в неплохом настроении")
    elif v > -0.15:
        parts.append("в ровном настроении")
    elif v > -0.5:
        parts.append("немного грустный")
    else:
        parts.append("расстроен")

    if e > 0.4:
        parts.append("бодрый")
    elif e < -0.4:
        parts.append("очень устал")
    elif e < -0.1:
        parts.append("подуставший")

    if i > 0.6:
        parts.append("заметно раздражён")
    elif i > 0.3:
        parts.append("слегка раздражён")
    return ", ".join(parts)


def mood_prompt_block(state: MoodState, recent_events: list[MoodEvent]) -> str:
    lines = [
        f"Сейчас ты {describe(state)} "
        f"(valence={state.valence:+.2f}, energy={state.energy:+.2f}, irritation={state.irritation:.2f}).",
        "Настроение должно влиять на тон: усталость — короче и медленнее, раздражение — суше, "
        "радость — теплее и шутливее. Но характер остаётся прежним.",
    ]
    if recent_events:
        lines.append("Что недавно повлияло на настроение:")
        for ev in recent_events:
            lines.append(f"- {ev.reason}")
    return "\n".join(lines)
