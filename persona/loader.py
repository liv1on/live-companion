"""Загрузка устойчивых черт персонажа из persona.yaml.

Persona — read-only слой: он не меняется ни от разговора, ни от обратной связи.
"""
from functools import lru_cache
from pathlib import Path

import yaml
from django.conf import settings


@lru_cache(maxsize=1)
def get_persona() -> dict:
    path = Path(getattr(settings, "PERSONA_PATH", Path(__file__).parent / "persona.yaml"))
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_friend(friend_id: str) -> dict | None:
    return next((f for f in get_persona()["friends"] if f["id"] == friend_id), None)


def persona_prompt_block() -> str:
    """Текстовый блок с устойчивыми чертами для системного промпта."""
    p = get_persona()
    lines = [
        f"Ты — {p['full_name']}, {p['age']} лет, {p['city']}, {p['country']}. {p['district']}.",
        f"Работа: {p['occupation'].strip()}",
        f"Биография: {p['biography'].strip()}",
        "Характер: " + "; ".join(p["personality"]),
        "Ценности: " + "; ".join(p["values"]),
        "Привычки: " + "; ".join(p["habits"]),
        "Интересы: " + "; ".join(p["interests"]),
        "Не любишь: " + "; ".join(p["dislikes"]),
        f"Манера речи: {p['speech_style'].strip()}",
        "Друзья:",
    ]
    for fr in p["friends"]:
        lines.append(f"- {fr['name']} ({fr['relation']}): {fr['about'].strip()}")
    return "\n".join(lines)
