from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("investor", "title", "notification_type", "is_read", "created_at")
    search_fields = ("title", "investor__client_id")
    list_filter = ("notification_type", "is_read")
    autocomplete_fields = ("investor",)
