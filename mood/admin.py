from django.contrib import admin

from .models import MoodEvent, MoodState


@admin.register(MoodState)
class MoodStateAdmin(admin.ModelAdmin):
    list_display = ("user_key", "valence", "energy", "irritation", "updated_at")


@admin.register(MoodEvent)
class MoodEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user_key", "source", "reason", "d_valence", "d_energy", "d_irritation")
    list_filter = ("source",)
