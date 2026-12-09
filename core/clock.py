"""Единая точка получения «текущего времени» для собеседника (с учётом перемотки)."""
from datetime import datetime, timedelta

from django.utils import timezone

from .models import SimClock


def get_clock(user_key: str) -> SimClock:
    clock, _ = SimClock.objects.get_or_create(user_key=user_key)
    return clock


def now(user_key: str) -> datetime:
    offset = (SimClock.objects.filter(user_key=user_key)
              .values_list("offset_hours", flat=True).first() or 0.0)
    return timezone.now() + timedelta(hours=offset)


def skip(user_key: str, hours: float) -> datetime:
    clock = get_clock(user_key)
    clock.offset_hours += hours
    clock.save(update_fields=["offset_hours"])
    return now(user_key)


def hours_since_last_seen(user_key: str) -> float | None:
    clock = get_clock(user_key)
    if clock.last_seen_at is None:
        return None
    return max(0.0, (now(user_key) - clock.last_seen_at).total_seconds() / 3600)


def touch(user_key: str) -> None:
    clock = get_clock(user_key)
    clock.last_seen_at = now(user_key)
    clock.save(update_fields=["last_seen_at"])
