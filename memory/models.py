from django.db import models


class UserFact(models.Model):
    """Факт о собеседнике, который персонаж запомнил.

    key — короткий машинный ключ (job, city, pet_name, upcoming_interview…),
    по нему факт обновляется, а не дублируется.
    """

    user_key = models.CharField(max_length=64, db_index=True)
    key = models.CharField(max_length=64)
    value = models.CharField(max_length=500)
    importance = models.PositiveSmallIntegerField(default=3)  # 1..5
    source_message = models.ForeignKey(
        "chat.Message", null=True, blank=True, on_delete=models.SET_NULL
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("user_key", "key")]
        ordering = ["-importance", "-updated_at"]

    def __str__(self):
        return f"{self.key}: {self.value}"


class CharacterEvent(models.Model):
    """Событие из жизни персонажа — канон, которому новые истории не должны противоречить.

    Все такие события вымышлены и в интерфейсе помечаются как личные истории,
    в отличие от проверяемых новостей.
    """

    user_key = models.CharField(max_length=64, db_index=True)
    summary = models.CharField(max_length=500)
    friend_id = models.CharField(max_length=32, blank=True)
    arc_id = models.CharField(max_length=64, blank=True)
    happened_at = models.DateTimeField()
    told_to_user = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-happened_at"]

    def __str__(self):
        return self.summary
