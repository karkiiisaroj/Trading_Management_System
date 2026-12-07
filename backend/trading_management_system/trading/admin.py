from django.contrib import admin

from .models import Holding, Order, Trade, TradingAccount, Transaction


@admin.register(TradingAccount)
class TradingAccountAdmin(admin.ModelAdmin):
    list_display = ("account_number", "investor", "broker", "is_active", "created_at")
    search_fields = ("account_number", "investor__client_id", "broker__broker_code")
    list_filter = ("is_active",)
    autocomplete_fields = ("investor", "broker")


@admin.register(Holding)
class HoldingAdmin(admin.ModelAdmin):
    list_display = ("investor", "security", "quantity", "average_cost", "updated_at")
    search_fields = ("investor__client_id", "security__symbol")

    # BR-A12: administrators inspect holdings. They are changed by trading
    # activity, not by hand. Comment these out temporarily if you need to
    # type a test holding in by hand.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id", "trading_account", "security", "order_type",
        "quantity", "price", "status", "created_at",
    )
    search_fields = ("trading_account__account_number", "security__symbol")
    list_filter = ("order_type", "status")
    autocomplete_fields = ("trading_account", "security")


@admin.register(Trade)
class TradeAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "quantity", "execution_price", "executed_at", "status")
    search_fields = (
        "order__trading_account__account_number",
        "order__security__symbol",
    )
    list_filter = ("status",)
    autocomplete_fields = ("order",)


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ("id", "trade", "transaction_type", "amount", "status", "created_at")
    list_filter = ("transaction_type", "status")
    autocomplete_fields = ("trade",)
