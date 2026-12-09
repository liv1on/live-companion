from django.db import models


class Message(models.Model):
    class Role(models.TextChoices):
        USER = "user", "Пользователь"
        CHARACTER = "character", "Персонаж"

    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает ответа"
        DONE = "done", "Отвечено"
        ERROR = "error", "Ошибка ответа"

    user_key = models.CharField(max_length=64, db_index=True)
    role = models.CharField(max_length=16, choices=Role.choices)
    text = models.TextField()
    # Для сообщений пользователя: получил ли он ответ.
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DONE)
    error = models.CharField(max_length=300, blank=True)
    # Для ответов персонажа: какой реакцией их сопроводить в интерфейсе.
    reaction = models.CharField(max_length=20, blank=True)
    # Персонаж написал первым (а не ответил на сообщение).
    initiative = models.BooleanField(default=False)
    # Ответ персонажа: на какие реальные новости он ссылался (показываются как источники).
    news = models.ManyToManyField("news.NewsItem", blank=True, related_name="messages")
    # Сообщение пользователя: новость, которую он открыл и хочет обсудить.
    about_news = models.ForeignKey("news.NewsItem", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    reply_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="replies")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"[{self.role}] {self.text[:40]}"
