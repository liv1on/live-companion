from django.contrib import admin

from .models import CharacterEvent, UserFact


@admin.register(UserFact)
class UserFactAdmin(admin.ModelAdmin):
    list_display = ("user_key", "key", "value", "importance", "updated_at")
    search_fields = ("key", "value")


@admin.register(CharacterEvent)
class CharacterEventAdmin(admin.ModelAdmin):
    list_display = ("happened_at", "user_key", "summary", "friend_id", "arc_id")
