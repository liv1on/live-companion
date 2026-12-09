from django.db import models


class MoodState(models.Model):
    """Текущее настроение персонажа (одна строка на собеседника).

    Оси:
      valence     -1 грусть … +1 радость
      energy      -1 вымотан … +1 бодр
      irritation   0 спокоен … 1 раздражён
    """

    user_key = models.CharField(max_length=64, unique=True)
    valence = models.FloatField(default=0.0)
    energy = models.FloatField(default=0.0)
    irritation = models.FloatField(default=0.0)
    updated_at = models.DateTimeField()

    def as_dict(self) -> dict:
        return {"valence": self.valence, "energy": self.energy, "irritation": self.irritation}


class MoodEvent(models.Model):
    """Журнал изменений настроения: что произошло и насколько сдвинуло оси.

    Именно эта таблица показывает связь «событие → изменение настроения».
    """

    class Source(models.TextChoices):
        CONVERSATION = "conversation", "Разговор"
        LIFE_EVENT = "life_event", "Событие жизни"
        NEWS = "news", "Новость"
        DECAY = "decay", "Время"

    user_key = models.CharField(max_length=64, db_index=True)
    source = models.CharField(max_length=20, choices=Source.choices)
    reason = models.CharField(max_length=300)
    d_valence = models.FloatField(default=0.0)
    d_energy = models.FloatField(default=0.0)
    d_irritation = models.FloatField(default=0.0)
    valence_after = models.FloatField()
    energy_after = models.FloatField()
    irritation_after = models.FloatField()
    message = models.ForeignKey("chat.Message", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
