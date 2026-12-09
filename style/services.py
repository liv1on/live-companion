"""Адаптация стиля общения.

Откуда берутся изменения:
  - feedback: собеседник прямо попросил («пиши короче», «меньше шуток»).
    LLM возвращает style_feedback, параметр сдвигается на один шаг.
  - conversation: собеседник явно вовлекается в тему или уходит от неё —
    меняется вес темы (topic_weights), мягче, чем при прямой просьбе.
  - manual: ползунки в интерфейсе.
  - reset: возврат к значениям из persona.

Ограничения (LIMITS) — это «коридор личности»: Айдар может стать лаконичнее
или серьёзнее, но не перестанет быть ироничным и разговорным.
"""
from persona.loader import get_persona

from .models import StyleChange, StyleSettings

PARAMS = ["verbosity", "initiative", "humor", "emoji", "slang"]

# (минимум, максимум) — пределы, в которых обратная связь может менять стиль.
LIMITS = {
    "verbosity": (0.15, 0.9),
    "initiative": (0.2, 0.9),
    "humor": (0.25, 0.9),   # совсем без юмора Айдар перестал бы быть собой
    "emoji": (0.0, 0.6),
    "slang": (0.1, 0.8),
}
DEFAULTS = {"verbosity": 0.45, "initiative": 0.6, "humor": 0.6, "emoji": 0.15, "slang": 0.4}
FEEDBACK_STEP = 0.2
TOPIC_STEP_FEEDBACK = 0.4
TOPIC_STEP_CONVERSATION = 0.1
TOPIC_LIMIT = 1.0

TOPICS = {
    "coffee": "кофе и работа в кофейне",
    "mountains": "горы и походы",
    "photo": "плёночная фотография",
    "music": "музыка и кино",
    "friends": "друзья и их истории",
    "news": "новости города и страны",
    "food": "еда и готовка",
}


def defaults() -> dict:
    return {**DEFAULTS, **(get_persona().get("style_defaults") or {})}


def get_settings(user_key: str) -> StyleSettings:
    s, _ = StyleSettings.objects.get_or_create(user_key=user_key, defaults={**defaults(), "topic_weights": {}})
    return s


def _clamp(param: str, value: float) -> float:
    lo, hi = LIMITS[param]
    return round(max(lo, min(hi, value)), 2)


def set_param(user_key: str, param: str, value: float, reason: str, source: str) -> StyleChange | None:
    s = get_settings(user_key)
    if param.startswith("topic:"):
        topic = param.split(":", 1)[1]
        if topic not in TOPICS:
            return None
        old = s.topic_weights.get(topic, 0.0)
        new = round(max(-TOPIC_LIMIT, min(TOPIC_LIMIT, value)), 2)
        if new == old:
            return None
        s.topic_weights = {**s.topic_weights, topic: new}
    elif param in PARAMS:
        old = getattr(s, param)
        new = _clamp(param, value)
        if new == old:
            return None
        setattr(s, param, new)
    else:
        return None
    s.save()
    return StyleChange.objects.create(user_key=user_key, param=param, old_value=old, new_value=new,
                                      reason=reason[:300], source=source)


def apply_feedback(user_key: str, param: str, direction: int, reason: str,
                   source: str = StyleChange.Source.FEEDBACK) -> StyleChange | None:
    """direction: +1 больше / -1 меньше."""
    direction = 1 if direction > 0 else -1
    s = get_settings(user_key)
    if param.startswith("topic:"):
        step = TOPIC_STEP_FEEDBACK if source == StyleChange.Source.FEEDBACK else TOPIC_STEP_CONVERSATION
        current = s.topic_weights.get(param.split(":", 1)[1], 0.0)
        return set_param(user_key, param, current + direction * step, reason, source)
    if param in PARAMS:
        return set_param(user_key, param, getattr(s, param) + direction * FEEDBACK_STEP, reason, source)
    return None


def reset(user_key: str) -> None:
    s = get_settings(user_key)
    for p, v in defaults().items():
        setattr(s, p, v)
    s.topic_weights = {}
    s.save()
    StyleChange.objects.create(user_key=user_key, param="*", old_value=None, new_value=None,
                               reason="сброс адаптации к исходному стилю", source=StyleChange.Source.RESET)


def as_dict(s: StyleSettings) -> dict:
    return {
        "params": {p: getattr(s, p) for p in PARAMS},
        "limits": LIMITS,
        "defaults": defaults(),
        "topics": {t: {"label": TOPICS[t], "weight": s.topic_weights.get(t, 0.0)} for t in TOPICS},
    }


def _level(v: float, words: tuple[str, str, str]) -> str:
    return words[0] if v < 0.35 else words[1] if v < 0.65 else words[2]


def style_prompt_block(user_key: str) -> str:
    s = get_settings(user_key)
    lines = [
        "Стиль общения (подстроен под собеседника; это манера, а не характер — личность не меняется):",
        "- Длина ответа: " + _level(s.verbosity, ("очень коротко, 1–2 предложения", "2–4 предложения",
                                                  "можно развёрнуто, до 6–7 предложений")),
        "- Инициатива: " + _level(s.initiative, ("в основном отвечай, свои темы поднимай редко",
                                                 "иногда предлагай свои темы и задавай встречный вопрос",
                                                 "охотно рассказывай о своём и задавай вопросы")),
        "- Юмор: " + _level(s.humor, ("сдержанно, лёгкая ирония изредка", "шути к месту",
                                      "много иронии и шуток")),
        "- Эмодзи: " + _level(s.emoji, ("почти не используй", "иногда", "часто")),
        "- Кыргызские словечки: " + _level(s.slang, ("редко", "иногда", "часто")),
    ]
    more = [TOPICS[t] for t, w in s.topic_weights.items() if w >= 0.3]
    less = [TOPICS[t] for t, w in s.topic_weights.items() if w <= -0.3]
    if more:
        lines.append("- Собеседнику интересны темы: " + ", ".join(more) + " — чаще их касайся.")
    if less:
        lines.append("- Собеседнику НЕ интересны темы: " + ", ".join(less) + " — сам их не поднимай.")
    return "\n".join(lines)


def opener_threshold_hours(user_key: str) -> float:
    """Чем ниже инициатива, тем дольше пауза, после которой персонаж пишет первым."""
    s = get_settings(user_key)
    return round(1 + (1 - s.initiative) * 8, 1)  # 0.9 → ~1.8 ч, 0.2 → ~7.4 ч
