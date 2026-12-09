from django.db import models


class NewsItem(models.Model):
    """Реальная новость из RSS. В отличие от историй персонажа — проверяемый факт со ссылкой."""

    source = models.CharField(max_length=100)
    title = models.CharField(max_length=500)
    url = models.URLField(max_length=1000, unique=True)
    summary = models.TextField(blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    fetched_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at", "-id"]

    def __str__(self):
        return f"[{self.source}] {self.title}"

    def as_dict(self) -> dict:
        return {"id": self.id, "source": self.source, "title": self.title, "url": self.url,
                "summary": self.summary,
                "published_at": self.published_at.isoformat() if self.published_at else None}
