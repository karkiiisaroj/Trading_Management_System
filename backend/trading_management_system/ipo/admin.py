from django.contrib import admin, messages

from . import services
from .models import IPO, IPOApplication


@admin.register(IPO)
class IPOAdmin(admin.ModelAdmin):
    list_display = (
        "issue_name", "security", "issue_price", "total_units",
        "opening_date", "closing_date", "status",
    )
    search_fields = ("issue_name", "security__symbol")
    list_filter = ("status",)
    autocomplete_fields = ("security",)
    actions = ["close_applications", "allot_units"]

    @admin.action(description="Close applications for selected IPOs")
    def close_applications(self, request, queryset):
        for ipo in queryset:
            try:
                services.close_ipo(ipo.pk)
                self.message_user(request, f"{ipo.issue_name}: closed.")
            except services.IPOError as error:
                self.message_user(request, str(error), level=messages.ERROR)

    @admin.action(description="Allot units for selected (closed) IPOs")
    def allot_units(self, request, queryset):
        for ipo in queryset:
            try:
                full, partial, none = services.allot_ipo(ipo.pk)
                self.message_user(
                    request,
                    f"{ipo.issue_name}: {full} full, {partial} partial, {none} not allotted.",
                )
            except services.IPOError as error:
                self.message_user(request, str(error), level=messages.ERROR)


@admin.register(IPOApplication)
class IPOApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "investor", "ipo", "requested_units", "allotted_units",
        "status", "applied_at", "processed_at",
    )
    search_fields = ("investor__client_id", "ipo__issue_name")
    list_filter = ("status",)
    autocomplete_fields = ("investor", "ipo")
