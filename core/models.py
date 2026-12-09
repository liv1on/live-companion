from django.db import models


class SimClock(models.Model):
    """Часы собеседника.

    offset_hours — сдвиг относительно реального времени. Нужен для демо:
    можно «перемотать» сутки и увидеть, как развилась жизнь персонажа,
    не дожидаясь реально.
    last_seen_at — когда собеседник последний раз был в чате (по этим часам).
    """

    user_key = models.CharField(max_length=64, unique=True)
    offset_hours = models.FloatField(default=0.0)
    last_seen_at = models.DateTimeField(null=True, blank=True)
