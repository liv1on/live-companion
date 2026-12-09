"""Клиент LLM с единым интерфейсом и структурированным JSON-ответом.

Провайдер выбирается переменной окружения LLM_PROVIDER: gemini | groq | anthropic | openai | mock.
mock работает без ключа — для тестов, демо и проверки сценария «сервис упал».
"""
import json
import logging
import os
import re
import time

import httpx
from pydantic import BaseModel, Field, ValidationError


log = logging.getLogger(__name__)


class LLMError(Exception):
    """Любой сбой внешнего сервиса: сеть, таймаут, 5xx, лимиты."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


RETRYABLE_STATUS = {429, 500, 502, 503, 504}


REACTIONS = ["calm", "happy", "laugh", "surprised", "sad", "annoyed", "tired", "thinking", "confused"]


class MoodDelta(BaseModel):
    valence: float = 0.0
    energy: float = 0.0
    irritation: float = 0.0
    reason: str = ""


class NewFact(BaseModel):
    key: str
    value: str
    importance: int = Field(default=3, ge=1, le=5)


class NewEvent(BaseModel):
    summary: str
    friend_id: str = ""
    arc_id: str = ""


class StyleFeedback(BaseModel):
    param: str            # verbosity | initiative | humor | emoji | slang | topic:<name>
    direction: int = -1   # +1 больше, -1 меньше
    reason: str = ""


class CharacterReply(BaseModel):
    """Структура, которую LLM обязан вернуть."""

    reply: str
    reaction: str = "calm"
    mood_delta: MoodDelta = MoodDelta()
    new_user_facts: list[NewFact] = []
    new_character_events: list[NewEvent] = []
    news_refs: list[int] = []
    style_feedback: list[StyleFeedback] = []      # прямые просьбы собеседника о стиле
    topic_signals: list[StyleFeedback] = []       # косвенные: тема явно интересна / неинтересна


def parse_reply(raw: str) -> CharacterReply:
    """Достаёт JSON из ответа модели. Если JSON сломан — весь текст считается репликой."""
    match = re.search(r"\{.*\}", raw, re.S)
    if match:
        try:
            data = CharacterReply.model_validate(json.loads(match.group(0)))
            if data.reaction not in REACTIONS:
                data.reaction = "calm"
            return data
        except (json.JSONDecodeError, ValidationError):
            pass
    return CharacterReply(reply=raw.strip() or "…")


class BaseClient:
    def complete(self, system: str, messages: list[dict]) -> str:
        raise NotImplementedError


class AnthropicClient(BaseClient):
    url = "https://api.anthropic.com/v1/messages"

    def __init__(self):
        self.key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not self.key:
            raise LLMError("Не задан ANTHROPIC_API_KEY в .env")
        self.model = os.environ.get("LLM_MODEL", "claude-sonnet-5-5")

    def complete(self, system, messages):
        try:
            r = httpx.post(
                self.url,
                headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"},
                json={"model": self.model, "max_tokens": 1024, "system": system,
                      "messages": [{"role": "assistant" if m["role"] == "character" else "user",
                                    "content": m["text"]} for m in messages]},
                timeout=float(os.environ.get("LLM_TIMEOUT", 40)),
            )
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json()["content"])
        except (httpx.HTTPError, KeyError) as e:
            raise LLMError(str(e)) from e


class OpenAICompatibleClient(BaseClient):
    """OpenAI и все сервисы с OpenAI-совместимым API (Gemini, Groq)."""

    url = "https://api.openai.com/v1/chat/completions"
    key_env = "OPENAI_API_KEY"
    default_model = "gpt-4o-mini"

    def __init__(self):
        self.key = os.environ.get(self.key_env, "")
        if not self.key:
            raise LLMError(f"Не задан {self.key_env} в .env")
        self.model = os.environ.get("LLM_MODEL") or self.default_model

    def _call(self, model, msgs):
        try:
            r = httpx.post(
                self.url,
                headers={"Authorization": f"Bearer {self.key}"},
                json={"model": model, "messages": msgs,
                      "response_format": {"type": "json_object"}},
                timeout=float(os.environ.get("LLM_TIMEOUT", 40)),
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"] or ""
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            raise LLMError(f"{code}: {e.response.text[:200]}", retryable=code in RETRYABLE_STATUS) from e
        except httpx.TimeoutException as e:
            raise LLMError(f"таймаут: {e}", retryable=True) from e
        except (httpx.HTTPError, KeyError, IndexError) as e:
            raise LLMError(str(e), retryable=isinstance(e, httpx.TransportError)) from e

    def complete(self, system, messages):
        msgs = [{"role": "system", "content": system}] + [
            {"role": "assistant" if m["role"] == "character" else "user", "content": m["text"]}
            for m in messages
        ]
        return with_retries(lambda model: self._call(model, msgs), self.model)


def with_retries(call, model: str):
    """Повторяет временные сбои (перегрузка, 429/5xx, таймаут) с паузой,
    а если не помогло — пробует запасную модель LLM_FALLBACK_MODEL."""
    attempts = int(os.environ.get("LLM_RETRIES", 2)) + 1
    models = [model] + [m for m in [os.environ.get("LLM_FALLBACK_MODEL", "").strip()] if m and m != model]
    last = None
    for mdl in models:
        for i in range(attempts):
            try:
                return call(mdl)
            except LLMError as e:
                last = e
                if not e.retryable:
                    raise
                log.warning("LLM %s, попытка %s/%s: %s", mdl, i + 1, attempts, e)
                if i + 1 < attempts:
                    time.sleep(float(os.environ.get("LLM_RETRY_DELAY", 1.5)) * (i + 1))
    raise last


class OpenAIClient(OpenAICompatibleClient):
    pass


class GeminiClient(OpenAICompatibleClient):
    # Gemini поддерживает OpenAI-совместимый эндпоинт.
    url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    key_env = "GEMINI_API_KEY"
    default_model = "gemini-flash-latest"


class GroqClient(OpenAICompatibleClient):
    url = "https://api.groq.com/openai/v1/chat/completions"
    key_env = "GROQ_API_KEY"
    default_model = "llama-3.3-70b-versatile"


class MockClient(BaseClient):
    """Простые правила вместо модели. Нужен, чтобы проект запускался без ключа.

    Если в сообщении есть слово «сбой», имитирует падение сервиса.
    """

    STORY = {
        "azamat_seoul": ["Азамат сказал, что прошёл последнее собеседование, и теперь ждёт решения до конца недели.",
                         "Азамату прислали оффер из Сеула. Он позвал Айдара на плов, чтобы всё обсудить."],
        "aiperi_exhibition": ["Айпери выбрала 12 снимков для выставки, два из них — снимки Айдара из Ала-Арчи.",
                              "В арт-кафе перенесли выставку на неделю: у них ремонт. Айпери злится."],
        "latte_championship": ["Айдар впервые за неделю вылил ровного лебедя, правда, одного из десяти.",
                               "Айдар записался на чемпионат официально — пути назад нет."],
    }

    def complete(self, system, messages):
        text = messages[-1]["text"].lower() if messages else ""
        if "сбой" in text or "MOCK_FAIL" in system:
            raise LLMError("mock: имитация недоступности сервиса")
        if "ЗАДАЧА: STORY_STEP" in system:
            arc = re.search(r"Продолжи сюжет (\w+)", messages[-1]["text"]).group(1)
            sec = re.search(r"Что уже было в этом сюжете:\n(.*?)\n\n", system, re.S)
            done = len([l for l in sec.group(1).splitlines() if "(пока ничего)" not in l]) if sec else 0
            steps = self.STORY.get(arc, ["Ничего особенного не произошло."])
            summary = steps[min(done, len(steps) - 1)]
            return json.dumps({"summary": summary, "mood_valence": 0.1, "mood_energy": -0.05,
                               "mood_reason": summary, "finished": done + 1 >= len(steps)},
                              ensure_ascii=False)
        if "ЗАДАЧА: OPENER" in system:
            first = "самый первый разговор" in system
            reply = ("Кандай! Я Айдар, варю кофе на Киевской. А ты чем занимаешься?" if first
                     else "Салам! Слушай, у меня тут новости, расскажу?")
            return json.dumps({"reply": reply, "reaction": "happy"}, ensure_ascii=False)
        out = {"reply": "Кандай! Я пока в тестовом режиме, но слушаю тебя.", "reaction": "calm",
               "mood_delta": {}, "new_user_facts": [], "new_character_events": []}
        news_ids = [int(x) for x in re.findall(r"^\[(\d+)\] ", system, re.M)]
        m = re.search(r"меня зовут (\w+)", text)
        if m:
            name = m.group(1).capitalize()
            out["reply"] = f"Жакшы, {name}, приятно познакомиться! Я Айдар."
            out["reaction"] = "happy"
            out["new_user_facts"] = [{"key": "name", "value": name, "importance": 5}]
            out["mood_delta"] = {"valence": 0.1, "reason": "познакомился с новым человеком"}
        elif any(w in text for w in ("дурак", "тупой", "бесишь")):
            out["reply"] = "Э, давай без этого. Что случилось?"
            out["reaction"] = "annoyed"
            out["mood_delta"] = {"valence": -0.15, "irritation": 0.25,
                                 "reason": "собеседник нагрубил"}
        elif "короче" in text:
            out["reply"] = "Понял, буду короче."
            out["style_feedback"] = [{"param": "verbosity", "direction": -1,
                                      "reason": "попросил писать короче"}]
        elif news_ids:
            out["reply"] = "Видел новость, обсудим?"
            out["news_refs"] = news_ids[:1]
            out["reaction"] = "surprised"
        elif "новост" in text:
            out["reply"] = "Честно, не видел сегодня новостей."
        elif "ха" in text or "смешн" in text:
            out["reply"] = "Ой-бой, насмешил)"
            out["reaction"] = "laugh"
            out["mood_delta"] = {"valence": 0.15, "reason": "посмеялся над шуткой собеседника"}
        return json.dumps(out, ensure_ascii=False)


CLIENTS = {"mock": MockClient, "anthropic": AnthropicClient, "openai": OpenAIClient,
           "gemini": GeminiClient, "groq": GroqClient}


def get_client() -> BaseClient:
    provider = current_provider()
    if provider not in CLIENTS:
        raise LLMError(f"Неизвестный LLM_PROVIDER={provider!r}. Допустимо: {', '.join(CLIENTS)}")
    return CLIENTS[provider]()


def current_provider() -> str:
    return os.environ.get("LLM_PROVIDER", "mock").strip().strip('"\'').lower() or "mock"


def provider_info() -> dict:
    """Что сейчас подключено — для /api/health. Сам ключ не раскрывается."""
    provider = current_provider()
    cls = CLIENTS.get(provider)
    key_env = getattr(cls, "key_env", None) or ("ANTHROPIC_API_KEY" if cls is AnthropicClient else None)
    return {
        "provider": provider,
        "known": cls is not None,
        "model": os.environ.get("LLM_MODEL") or getattr(cls, "default_model", None) or
                 ("claude-sonnet-5-5" if cls is AnthropicClient else None),
        "key_env": key_env,
        "key_set": bool(os.environ.get(key_env)) if key_env else None,
    }
