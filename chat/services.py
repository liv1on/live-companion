"""Основной цикл ответа персонажа.

1. Сообщение пользователя сохраняется ДО обращения к LLM (status=pending),
   поэтому при сбое внешнего сервиса переписка не теряется.
2. Собирается промпт из слоёв (persona, настроение, память, канон).
3. Ответ LLM валидируется и применяется: реплика, настроение, факты, события.
4. При ошибке сообщение помечается status=error, его можно отправить повторно.
"""
from django.db import transaction

from memory.services import add_character_event, upsert_fact
from mood.services import apply_delta

from .llm import LLMError, get_client, parse_reply
from .models import Message
from .prompt import build_system_prompt

HISTORY_LIMIT = 20


def save_user_message(user_key: str, text: str) -> Message:
    return Message.objects.create(
        user_key=user_key, role=Message.Role.USER, text=text.strip(), status=Message.Status.PENDING
    )


def _history(user_key: str, upto: Message) -> list[dict]:
    qs = (Message.objects.filter(user_key=user_key, id__lte=upto.id)
          .exclude(role=Message.Role.USER, status=Message.Status.ERROR)
          .order_by("-id")[:HISTORY_LIMIT])
    msgs = [{"role": m.role, "text": m.text} for m in reversed(qs)]
    # Неудачные сообщения выкинуты из истории, но текущее (повторяемое) нужно вернуть.
    if not msgs or msgs[-1]["text"] != upto.text:
        msgs.append({"role": "user", "text": upto.text})
    return msgs


def generate_reply(user_msg: Message) -> Message:
    """Получает ответ персонажа на сохранённое сообщение. Бросает LLMError при сбое."""
    user_key = user_msg.user_key
    try:
        raw = get_client().complete(build_system_prompt(user_key), _history(user_key, user_msg))
    except LLMError as e:
        user_msg.status = Message.Status.ERROR
        user_msg.error = str(e)[:300]
        user_msg.save(update_fields=["status", "error"])
        raise

    data = parse_reply(raw)
    with transaction.atomic():
        reply = Message.objects.create(
            user_key=user_key, role=Message.Role.CHARACTER, text=data.reply,
            reaction=data.reaction, reply_to=user_msg,
        )
        user_msg.status = Message.Status.DONE
        user_msg.error = ""
        user_msg.save(update_fields=["status", "error"])

        md = data.mood_delta
        apply_delta(user_key, md.model_dump(), reason=md.reason or "разговор", message=reply)
        for f in data.new_user_facts:
            upsert_fact(user_key, f.key, f.value, f.importance, message=user_msg)
        for ev in data.new_character_events:
            add_character_event(user_key, ev.summary, ev.friend_id, ev.arc_id)
    return reply
