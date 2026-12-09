from django.contrib import admin

from .models import StyleChange, StyleSettings


@admin.register(StyleSettings)
class StyleSettingsAdmin(admin.ModelAdmin):
    list_display = ("user_key", "verbosity", "initiative", "humor", "emoji", "slang", "updated_at")


@admin.register(StyleChange)
class StyleChangeAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user_key", "param", "old_value", "new_value", "source", "reason")
    list_filter = ("source",)
