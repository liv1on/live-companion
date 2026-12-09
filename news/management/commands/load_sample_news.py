from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from news.models import NewsItem


class Command(BaseCommand):
    help = "Загрузить примеры новостей (офлайн-режим, когда RSS недоступен). Помечены «ПРИМЕР»."

    def handle(self, *args, **opts):
        call_command("loaddata", "sample_news", verbosity=0)
        # свежая дата загрузки, чтобы примеры попадали в выборку «за последние дни»
        NewsItem.objects.filter(url__startswith="https://example.com/sample-news/").update(fetched_at=timezone.now())
        self.stdout.write(self.style.SUCCESS("Примеры новостей загружены"))
