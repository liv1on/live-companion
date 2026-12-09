"""HTTP API на Django Ninja.

user_key — идентификатор собеседника. Фронтенд генерирует его один раз
и хранит у себя; так у каждого браузера своя память и своё настроение.
"""
from django.conf import settings
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError

from memory.models import CharacterEvent, UserFact
from mood.models import MoodEvent
from mood.services import describe, get_state
from persona.loader import get_persona

from core import clock
from news import services as news_service
from news.models import NewsItem
from stories.models import StoryArc
from style import services as style_service
from style.models import StyleChange

from .llm import LLMError, provider_info
from .models import Message
from .services import generate_reply, save_user_message

api = NinjaAPI(title="Живой собеседник", version="0.1")


class UserIn(Schema):
    user_key: str


class SkipIn(Schema):
    user_key: str
    hours: float = 24


class ChatIn(Schema):
    user_key: str
    text: str
    news_id: int | None = None  # «обсудить эту новость» из интерфейса


class StyleIn(Schema):
    user_key: str
    params: dict[str, float]  # {"verbosity": 0.3, "topic:news": -0.5}


def _msg(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "text": m.text, "status": m.status,
            "reaction": m.reaction, "error": m.error, "initiative": m.initiative,
            "created_at": m.created_at.isoformat(),
            "news": [n.as_dict() for n in m.news.all()] if m.role == Message.Role.CHARACTER else [],
            "about_news": m.about_news.as_dict() if m.about_news_id else None}


def _mood(user_key: str) -> dict:
    s = get_state(user_key)
    last = MoodEvent.objects.filter(user_key=user_key).first()
    return {**{k: round(v, 2) for k, v in s.as_dict().items()}, "label": describe(s),
            "last_reason": last.reason if last else None}


@api.get("/health")
def health(request):
    """Какая модель подключена. Удобно проверять, подхватился ли .env."""
    return {"ok": True, "llm": provider_info()}


@api.get("/persona")
def persona(request):
    p = get_persona()
    return {"name": p["name"], "age": p["age"], "city": p["city"], "occupation": p["occupation"],
            "friends": [{"id": f["id"], "name": f["name"], "relation": f["relation"]}
                        for f in p["friends"]]}


@api.get("/state")
def state(request, user_key: str):
    msgs = Message.objects.filter(user_key=user_key).order_by("-id")[:50]
    return {
        "mood": _mood(user_key),
        "messages": [_msg(m) for m in reversed(msgs)],
        "facts": [{"key": f.key, "value": f.value, "importance": f.importance}
                  for f in UserFact.objects.filter(user_key=user_key)],
        "events": [{"summary": e.summary, "friend_id": e.friend_id,
                    "happened_at": e.happened_at.isoformat()}
                   for e in CharacterEvent.objects.filter(user_key=user_key)[:20]],
        "mood_log": [{"reason": e.reason, "source": e.source,
                      "delta": {"valence": round(e.d_valence, 2), "energy": round(e.d_energy, 2),
                                "irritation": round(e.d_irritation, 2)},
                      "created_at": e.created_at.isoformat()}
                     for e in MoodEvent.objects.filter(user_key=user_key)[:20]],
        "arcs": [{"id": a.arc_id, "title": a.title, "friend_id": a.friend_id, "step": a.step,
                  "status": a.status} for a in StoryArc.objects.filter(user_key=user_key)],
        "now": clock.now(user_key).isoformat(),
        "style": style_service.as_dict(style_service.get_settings(user_key)),
        "style_log": _style_log(user_key),
    }


def _style_log(user_key: str) -> list[dict]:
    return [{"param": c.param, "old": c.old_value, "new": c.new_value, "reason": c.reason,
             "source": c.source, "created_at": c.created_at.isoformat()}
            for c in StyleChange.objects.filter(user_key=user_key)[:20]]


@api.get("/news")
def news(request, refresh: bool = True):
    """Свежие новости Кыргызстана с источниками. При сбое лент отдаются сохранённые."""
    stats = news_service.refresh() if refresh else {"skipped": True}
    return {"items": [n.as_dict() for n in news_service.latest(limit=15)], "refresh": stats}


@api.get("/style")
def style_get(request, user_key: str):
    return {**style_service.as_dict(style_service.get_settings(user_key)),
            "log": _style_log(user_key)}


@api.patch("/style")
def style_set(request, payload: StyleIn):
    """Ручная настройка (ползунки). Значения всё равно обрезаются по LIMITS."""
    for param, value in payload.params.items():
        style_service.set_param(payload.user_key, param, value, "ручная настройка",
                                StyleChange.Source.MANUAL)
    return style_get(request, payload.user_key)


@api.post("/style/reset")
def style_reset(request, payload: UserIn):
    style_service.reset(payload.user_key)
    return style_get(request, payload.user_key)


@api.post("/session/open")
def session_open(request, payload: UserIn):
    """Вызывается при открытии чата: жизнь персонажа за время паузы + сообщение первым."""
    from stories.services import open_session  # локальный импорт: stories зависит от chat

    res = open_session(payload.user_key)
    return {
        "hours_away": res["hours_away"],
        "events": [{"summary": e.summary, "friend_id": e.friend_id, "arc_id": e.arc_id}
                   for e in res["events"]],
        "opener": _msg(res["opener"]) if res["opener"] else None,
        "mood": _mood(payload.user_key),
    }


@api.post("/debug/reset")
def debug_reset(request, payload: UserIn):
    """Полный сброс собеседника (переписка, настроение, память, сюжеты, стиль). Только при DEBUG."""
    if not settings.DEBUG:
        raise HttpError(404, "Not found")
    from core.services import reset_user
    return {"deleted": reset_user(payload.user_key)}


@api.post("/debug/skip")
def debug_skip(request, payload: SkipIn):
    """Перемотка времени для демо: «прошли сутки». Доступно только при DEBUG."""
    if not settings.DEBUG:
        raise HttpError(404, "Not found")
    if not 0 < payload.hours <= 24 * 14:
        raise HttpError(400, "hours: от 0 до 336")
    return {"now": clock.skip(payload.user_key, payload.hours).isoformat()}


@api.post("/chat")
def chat(request, payload: ChatIn):
    if not payload.text.strip():
        raise HttpError(400, "Пустое сообщение")
    about = None
    if payload.news_id is not None:
        about = NewsItem.objects.filter(id=payload.news_id).first()
        if not about:
            raise HttpError(404, "Новость не найдена")
    user_msg = save_user_message(payload.user_key, payload.text, about_news=about)
    clock.touch(payload.user_key)
    return _respond(user_msg)


@api.post("/messages/{message_id}/retry")
def retry(request, message_id: int, user_key: str):
    user_msg = Message.objects.filter(id=message_id, user_key=user_key,
                                      role=Message.Role.USER).first()
    if not user_msg:
        raise HttpError(404, "Сообщение не найдено")
    if user_msg.status == Message.Status.DONE:
        raise HttpError(409, "На это сообщение уже есть ответ")
    return _respond(user_msg)


def _respond(user_msg: Message):
    try:
        reply = generate_reply(user_msg)
    except LLMError:
        user_msg.refresh_from_db()
        # 503, но сообщение пользователя сохранено со статусом error — его можно повторить.
        return api.create_response(
            None,
            {"detail": "Айдар сейчас не может ответить. Сообщение сохранено, попробуй ещё раз.",
             "user_message": _msg(user_msg)},
            status=503,
        )
    user_msg.refresh_from_db()
    ev = MoodEvent.objects.filter(message=reply).first()
    style_changed = StyleChange.objects.filter(
        user_key=user_msg.user_key, source=StyleChange.Source.FEEDBACK,
        created_at__gte=user_msg.created_at).exists()
    return {
        "user_message": _msg(user_msg),
        "reply": _msg(reply),
        "mood": _mood(user_msg.user_key),
        # что именно этот ответ сделал с настроением — для подписи под аватаром
        "mood_change": {"reason": ev.reason,
                        "delta": {"valence": round(ev.d_valence, 2), "energy": round(ev.d_energy, 2),
                                  "irritation": round(ev.d_irritation, 2)}} if ev else None,
        "style_changed": style_changed,
    }
