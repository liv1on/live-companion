"""Основной цикл ответа персонажа.

1. Сообщение пользователя сохраняется ДО обращения к LLM (status=pending),
   поэтому при сбое внешнего сервиса переписка не теряется.
2. Собирается промпт из слоёв (persona, настроение, память, канон).
3. Ответ LLM валидируется и применяется: реплика, настроение, факты, события.
4. При ошибке сообщение помечается status=error, его можно отправить повторно.
"""
import re

from django.db import transaction

from memory.services import add_character_event, upsert_fact
from mood.services import apply_delta
from news import services as news_service
from news.models import NewsItem
from style.models import StyleChange
from style.services import apply_feedback

from .llm import LLMError, get_client, parse_reply
from .models import Message
from .prompt import build_system_prompt

HISTORY_LIMIT = 20
NEWS_MARK = re.compile(r"\s*\[(\d+)\]")


def extract_news_refs(text: str, refs: list[int], allowed: set[int]) -> tuple[str, list[int]]:
    """Модель иногда пишет id новости прямо в тексте («… [62]») вместо news_refs.
    Забираем такие пометки в источники и убираем их из реплики."""
    found = [int(x) for x in NEWS_MARK.findall(text)]
    ids = [i for i in dict.fromkeys([*refs, *found]) if i in allowed]
    clean = NEWS_MARK.sub(lambda m: "" if int(m.group(1)) in allowed else m.group(0), text)
    return re.sub(r"\s+([.,!?])", r"\1", clean).strip(), ids


def save_user_message(user_key: str, text: str, about_news: NewsItem | None = None) -> Message:
    return Message.objects.create(
        user_key=user_key, role=Message.Role.USER, text=text.strip(),
        status=Message.Status.PENDING, about_news=about_news,
    )


def _news_for(user_msg: Message) -> list[NewsItem] | None:
    """Новости попадают в промпт, только если они нужны: пользователь открыл новость
    или спросил о новостях. Иначе персонаж не отвлекается на них."""
    if user_msg.about_news_id:
        return [user_msg.about_news]
    if news_service.wants_news(user_msg.text):
        news_service.refresh()  # с кешем; при сбое лент останутся сохранённые новости
        return news_service.latest()
    return None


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
        news = _news_for(user_msg)
        raw = get_client().complete(build_system_prompt(user_key, news=news), _history(user_key, user_msg))
    except LLMError as e:
        user_msg.status = Message.Status.ERROR
        user_msg.error = str(e)[:300]
        user_msg.save(update_fields=["status", "error"])
        raise

    data = parse_reply(raw)
    allowed = {n.id for n in (news or [])}
    data.reply, news_ids = extract_news_refs(data.reply, data.news_refs, allowed)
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
        reply.news.set(news_ids)  # только новости, которые модели реально показали
        for fb in data.style_feedback:
            apply_feedback(user_key, fb.param, fb.direction, fb.reason or "просьба собеседника",
                           StyleChange.Source.FEEDBACK)
        for sig in data.topic_signals:
            if sig.param.startswith("topic:"):
                apply_feedback(user_key, sig.param, sig.direction, sig.reason or "реакция на тему",
                               StyleChange.Source.CONVERSATION)
    return reply
