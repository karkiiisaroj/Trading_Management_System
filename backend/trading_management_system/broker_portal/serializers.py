from decimal import Decimal

from rest_framework import serializers

from accounts.models import Investor
from trading.models import TradingAccount
from trading.services import OPEN_STATUSES
from trading.order_serializers import OrderSerializer, TradeSerializer, TransactionSerializer

from .models import BrokerActivity


class BrokerInvestorSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    full_name = serializers.SerializerMethodField()
    account_number = serializers.SerializerMethodField()
    assigned_since = serializers.SerializerMethodField()
    holdings_count = serializers.SerializerMethodField()

    class Meta:
        model = Investor
        fields = [
            "id", "client_id", "username", "full_name", "email", "phone",
            "account_number", "assigned_since", "holdings_count",
            "is_active", "created_at",
        ]
        read_only_fields = fields

    def _broker(self):
        return self.context["request"].user.broker_profile

    def get_full_name(self, obj) -> str:
        return obj.user.get_full_name() or obj.user.username

    def get_account_number(self, obj) -> str:
        account = obj.trading_accounts.filter(broker=self._broker()).order_by("id").first()
        return account.account_number if account else ""

    def get_assigned_since(self, obj) -> str | None:
        link = obj.broker_assignments.filter(broker=self._broker()).first()
        return link.assigned_at.date().isoformat() if link else None

    def get_holdings_count(self, obj) -> int:
        return obj.holdings.filter(quantity__gt=0).count()


class BrokerAccountSerializer(serializers.ModelSerializer):
    client_id = serializers.CharField(source="investor.client_id", read_only=True)
    investor_name = serializers.SerializerMethodField()
    open_orders = serializers.SerializerMethodField()

    class Meta:
        model = TradingAccount
        fields = [
            "id", "account_number", "client_id", "investor_name",
            "open_orders", "is_active", "created_at",
        ]
        read_only_fields = fields

    def get_investor_name(self, obj) -> str:
        return obj.investor.user.get_full_name() or obj.investor.user.username

    def get_open_orders(self, obj) -> int:
        return obj.orders.filter(status__in=OPEN_STATUSES).count()


class BrokerOrderSerializer(OrderSerializer):
    client_id = serializers.CharField(
        source="trading_account.investor.client_id", read_only=True
    )

    class Meta(OrderSerializer.Meta):
        fields = OrderSerializer.Meta.fields + ["client_id"]
        read_only_fields = fields


class RejectInputSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)


class ExecuteInputSerializer(serializers.Serializer):
    quantity = serializers.DecimalField(
        max_digits=18, decimal_places=4, min_value=Decimal("0.0001"), required=False
    )
    execution_price = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False
    )


class BrokerDashboardSerializer(serializers.Serializer):
    investors = serializers.IntegerField()
    trading_accounts = serializers.IntegerField()
    pending_orders = serializers.IntegerField()
    submitted_orders = serializers.IntegerField()
    trades_today = serializers.IntegerField()
    securities = serializers.IntegerField()


class BrokerTradeSerializer(TradeSerializer):
    client_id = serializers.CharField(
        source="order.trading_account.investor.client_id", read_only=True
    )

    class Meta(TradeSerializer.Meta):
        fields = TradeSerializer.Meta.fields + ["client_id"]
        read_only_fields = fields


class BrokerTransactionSerializer(TransactionSerializer):
    client_id = serializers.CharField(
        source="trade.order.trading_account.investor.client_id", read_only=True
    )

    class Meta(TransactionSerializer.Meta):
        fields = TransactionSerializer.Meta.fields + ["client_id"]
        read_only_fields = fields


class BrokerActivitySerializer(serializers.ModelSerializer):
    client_id = serializers.CharField(
        source="order.trading_account.investor.client_id", read_only=True
    )

    class Meta:
        model = BrokerActivity
        fields = ["id", "created_at", "action", "client_id", "order", "details"]
        read_only_fields = fields


class BrokerNotificationSerializer(serializers.Serializer):
    kind = serializers.CharField()
    title = serializers.CharField()
    message = serializers.CharField()
    time = serializers.DateTimeField()


class StatusUpdateSerializer(serializers.Serializer):
    """One call for the app's status dialog."""

    status = serializers.ChoiceField(
        choices=["SUBMITTED", "PARTIALLY_EXECUTED", "EXECUTED", "CANCELLED", "REJECTED"]
    )
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)
    quantity = serializers.DecimalField(
        max_digits=18, decimal_places=4, min_value=Decimal("0.0001"), required=False
    )
    execution_price = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False
    )
