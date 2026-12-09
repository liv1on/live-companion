from django.core.management.base import BaseCommand, CommandError

from core.services import reset_user


class Command(BaseCommand):
    help = "Сбросить состояние собеседника (переписка, настроение, память, сюжеты, стиль)."

    def add_arguments(self, parser):
        parser.add_argument("--user", help="user_key собеседника (виден в /api/state и localStorage)")
        parser.add_argument("--all", action="store_true", help="сбросить всех собеседников")

    def handle(self, *args, **opts):
        if not opts["user"] and not opts["all"]:
            raise CommandError("Укажите --user <key> или --all")
        res = reset_user(None if opts["all"] else opts["user"])
        self.stdout.write(self.style.SUCCESS("Удалено: " + ", ".join(f"{k}={v}" for k, v in res.items())))
