from django.db import models


class StoryArc(models.Model):
    """Сюжетная линия из жизни персонажа (например, «Азамат и оффер из Сеула»).

    Стартовые сюжеты берутся из persona.yaml. Каждый шаг сюжета сохраняется
    как CharacterEvent с arc_id — это канон, на который опираются следующие шаги.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Идёт"
        FINISHED = "finished", "Завершён"

    user_key = models.CharField(max_length=64, db_index=True)
    arc_id = models.CharField(max_length=64)
    title = models.CharField(max_length=200)
    friend_id = models.CharField(max_length=32, blank=True)
    premise = models.TextField()
    step = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    last_advanced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("user_key", "arc_id")]

    def __str__(self):
        return f"{self.title} (шаг {self.step}, {self.status})"
