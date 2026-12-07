from django.contrib import admin

from .models import BrokerSecurityAssignment, Company, MarketData, Security


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "registration_number", "sector", "is_active", "created_at")
    search_fields = ("name", "registration_number", "sector")
    list_filter = ("is_active", "sector")


@admin.register(Security)
class SecurityAdmin(admin.ModelAdmin):
    list_display = ("symbol", "name", "company", "security_type", "isin", "is_active")
    search_fields = ("symbol", "name", "isin", "company__name")
    list_filter = ("security_type", "is_active")
    autocomplete_fields = ("company",)


@admin.register(MarketData)
class MarketDataAdmin(admin.ModelAdmin):
    list_display = (
        "security", "trading_date", "open_price", "high_price",
        "low_price", "close_price", "volume", "turnover",
    )
    search_fields = ("security__symbol",)
    list_filter = ("trading_date",)
    date_hierarchy = "trading_date"
    autocomplete_fields = ("security",)


@admin.register(BrokerSecurityAssignment)
class BrokerSecurityAssignmentAdmin(admin.ModelAdmin):
    list_display = ("broker", "security", "is_active", "assigned_at")
    search_fields = ("broker__broker_code", "security__symbol")
    list_filter = ("is_active",)
    autocomplete_fields = ("broker", "security")
