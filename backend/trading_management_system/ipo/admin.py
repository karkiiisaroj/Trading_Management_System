from django.contrib import admin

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


@admin.register(IPOApplication)
class IPOApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "investor", "ipo", "requested_units", "allotted_units",
        "status", "applied_at", "processed_at",
    )
    search_fields = ("investor__client_id", "ipo__issue_name")
    list_filter = ("status",)
    autocomplete_fields = ("investor", "ipo")
