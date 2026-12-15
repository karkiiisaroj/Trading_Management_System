from decimal import Decimal

from rest_framework import serializers

from accounts.models import Investor
from trading.models import TradingAccount
from trading.order_serializers import OrderSerializer, TradeSerializer, TransactionSerializer

from .models import BrokerActivity


class BrokerInvestorSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = Investor
        fields = ["id", "client_id", "username", "full_name", "phone", "is_active", "created_at"]
        read_only_fields = fields

    def get_full_name(self, obj) -> str:
        return obj.user.get_full_name() or obj.user.username


class BrokerAccountSerializer(serializers.ModelSerializer):
    client_id = serializers.CharField(source="investor.client_id", read_only=True)

    class Meta:
        model = TradingAccount
        fields = ["id", "account_number", "client_id", "is_active", "created_at"]
        read_only_fields = fields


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
