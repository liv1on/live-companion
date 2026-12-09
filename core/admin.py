from django.contrib import admin

from .models import SimClock


@admin.register(SimClock)
class SimClockAdmin(admin.ModelAdmin):
    list_display = ("user_key", "offset_hours", "last_seen_at")
