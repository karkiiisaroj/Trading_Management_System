from django.contrib import admin

from .models import BrokerActivity


@admin.register(BrokerActivity)
class BrokerActivityAdmin(admin.ModelAdmin):
    list_display = ("created_at", "broker", "action", "order", "details")
    list_filter = ("action", "broker")
    # An audit trail: viewable, not editable.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
