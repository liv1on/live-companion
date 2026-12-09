"""Получение реальных новостей Кыргызстана из RSS.

- Ленты опрашиваются не чаще раза в NEWS_REFRESH_MINUTES (кеш).
- Если лента недоступна, используются уже сохранённые новости — чат не ломается.
- Новости в промпте помечены id, модель возвращает news_refs, и ответ
  показывается со ссылками на источники.
"""
import html
import logging
import re
import xml.etree.ElementTree as ET
from datetime import timedelta
from email.utils import parsedate_to_datetime

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .models import NewsItem

log = logging.getLogger(__name__)
CACHE_KEY = "news:last_refresh"

NEWS_TRIGGERS = ("новост", "что нового в город", "что в городе", "что происходит", "слышал",
                 "в бишкеке", "в кыргызстан", "в стране")


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_rss(xml_text: str, source: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    items = []
    for it in root.iter("item"):
        title = _clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        if not title or not link.startswith("http"):
            continue
        published = None
        if it.findtext("pubDate"):
            try:
                published = parsedate_to_datetime(it.findtext("pubDate"))
            except (TypeError, ValueError):
                pass
        items.append({"source": source, "title": title[:500], "url": link[:1000],
                      "summary": _clean(it.findtext("description"))[:600],
                      "published_at": published})
    return items


def refresh(force: bool = False) -> dict:
    """Обновляет новости из всех лент. Возвращает статистику по каждой ленте."""
    if getattr(settings, "NEWS_OFFLINE", False):
        return {"offline": True}
    if not force and cache.get(CACHE_KEY):
        return {"skipped": True}
    stats = {}
    for source, url in settings.NEWS_FEEDS:
        try:
            r = httpx.get(url, timeout=10, follow_redirects=True,
                          headers={"User-Agent": "LiveCompanion/0.1 (test project)"})
            r.raise_for_status()
            items = parse_rss(r.text, source)
        except (httpx.HTTPError, ET.ParseError) as e:
            log.warning("Лента %s недоступна: %s", source, e)
            stats[source] = f"ошибка: {type(e).__name__}"
            continue
        created = 0
        for item in items[:30]:
            _, is_new = NewsItem.objects.get_or_create(url=item["url"], defaults=item)
            created += is_new
        stats[source] = f"новых: {created}"
    cache.set(CACHE_KEY, True, settings.NEWS_REFRESH_MINUTES * 60)
    return stats


def latest(limit: int = 6, max_age_days: int = 3) -> list[NewsItem]:
    fresh = NewsItem.objects.filter(fetched_at__gte=timezone.now() - timedelta(days=max_age_days))
    return list(fresh[:limit])


def wants_news(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in NEWS_TRIGGERS)


def news_prompt_block(items: list[NewsItem]) -> str:
    if not items:
        return ("Блок новостей пуст: ты сейчас не видел свежих новостей. Если спросят — честно скажи, "
                "что не в курсе, и не выдумывай события.")
    lines = ["РЕАЛЬНЫЕ НОВОСТИ (проверяемые, из СМИ). Это не твои истории. Если обсуждаешь новость — "
             "укажи её id в news_refs (НЕ пиши id и квадратные скобки в тексте reply — источник покажется сам) и не добавляй фактов, которых нет в заголовке и описании. "
             "Своё мнение и эмоции — можно, но отделяй их от фактов:"]
    for n in items:
        lines.append(f"[{n.id}] {n.source}: {n.title}. {n.summary[:250]}")
    return "\n".join(lines)
