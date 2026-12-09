from django.contrib import admin

from .models import StoryArc


@admin.register(StoryArc)
class StoryArcAdmin(admin.ModelAdmin):
    list_display = ("user_key", "title", "friend_id", "step", "status", "last_advanced_at")
    list_filter = ("status",)
