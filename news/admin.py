from django.contrib import admin

from .models import NewsItem


@admin.register(NewsItem)
class NewsItemAdmin(admin.ModelAdmin):
    list_display = ("published_at", "source", "title")
    list_filter = ("source",)
    search_fields = ("title",)
