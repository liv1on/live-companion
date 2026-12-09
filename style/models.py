from django.db import models


class StyleSettings(models.Model):
    """Адаптируемые параметры общения. Меняются только в пределах из style/services.LIMITS,
    поэтому обратная связь не может «стереть» личность персонажа."""

    user_key = models.CharField(max_length=64, unique=True)
    verbosity = models.FloatField()    # длина ответов
    initiative = models.FloatField()   # как часто сам поднимает темы и пишет первым
    humor = models.FloatField()        # сколько шуток и иронии
    emoji = models.FloatField()        # частота эмодзи
    slang = models.FloatField()        # кыргызские словечки
    topic_weights = models.JSONField(default=dict)  # {"coffee": 0.2, "news": -0.3, ...}
    updated_at = models.DateTimeField(auto_now=True)


class StyleChange(models.Model):
    """Журнал адаптации: что изменилось, почему и откуда (просьба, разговор, ручная настройка, сброс)."""

    class Source(models.TextChoices):
        FEEDBACK = "feedback", "Обратная связь"
        CONVERSATION = "conversation", "Разговор"
        MANUAL = "manual", "Ручная настройка"
        RESET = "reset", "Сброс"

    user_key = models.CharField(max_length=64, db_index=True)
    param = models.CharField(max_length=64)
    old_value = models.FloatField(null=True)
    new_value = models.FloatField(null=True)
    reason = models.CharField(max_length=300)
    source = models.CharField(max_length=16, choices=Source.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
