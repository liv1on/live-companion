"""HTTP API на Django Ninja.

user_key — идентификатор собеседника. Фронтенд генерирует его один раз
и хранит у себя; так у каждого браузера своя память и своё настроение.
"""
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError

from memory.models import CharacterEvent, UserFact
from mood.models import MoodEvent
from mood.services import describe, get_state
from persona.loader import get_persona

from .llm import LLMError
from .models import Message
from .services import generate_reply, save_user_message

api = NinjaAPI(title="Живой собеседник", version="0.1")


class ChatIn(Schema):
    user_key: str
    text: str


def _msg(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "text": m.text, "status": m.status,
            "reaction": m.reaction, "error": m.error, "created_at": m.created_at.isoformat()}


def _mood(user_key: str) -> dict:
    s = get_state(user_key)
    last = MoodEvent.objects.filter(user_key=user_key).first()
    return {**s.as_dict(), "label": describe(s),
            "last_reason": last.reason if last else None}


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
                      "delta": {"valence": e.d_valence, "energy": e.d_energy,
                                "irritation": e.d_irritation},
                      "created_at": e.created_at.isoformat()}
                     for e in MoodEvent.objects.filter(user_key=user_key)[:20]],
    }


@api.post("/chat")
def chat(request, payload: ChatIn):
    if not payload.text.strip():
        raise HttpError(400, "Пустое сообщение")
    user_msg = save_user_message(payload.user_key, payload.text)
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
    return {"user_message": _msg(user_msg), "reply": _msg(reply), "mood": _mood(user_msg.user_key)}
