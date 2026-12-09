from django.contrib import admin

from .models import Message


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user_key", "role", "status", "reaction", "text")
    list_filter = ("role", "status")
