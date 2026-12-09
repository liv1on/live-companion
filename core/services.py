"""Полный сброс состояния собеседника: переписка, настроение, память, сюжеты, стиль, часы.
Persona (persona.yaml) и новости не трогаются."""
from chat.models import Message
from memory.models import CharacterEvent, UserFact
from mood.models import MoodEvent, MoodState
from stories.models import StoryArc
from style.models import StyleChange, StyleSettings

from .models import SimClock

MODELS = [Message, MoodEvent, MoodState, UserFact, CharacterEvent, StoryArc, StyleChange,
          StyleSettings, SimClock]


def reset_user(user_key: str | None) -> dict:
    """user_key=None — сбросить всех собеседников."""
    out = {}
    for m in MODELS:
        qs = m.objects.all() if user_key is None else m.objects.filter(user_key=user_key)
        out[m.__name__] = qs.delete()[0]
    return out
