from decimal import Decimal

from rest_framework import serializers

from .models import Order, Trade, TradingAccount, Transaction

TWO_PLACES = Decimal("0.01")


class TradingAccountSerializer(serializers.ModelSerializer):
    broker_code = serializers.CharField(source="broker.broker_code", read_only=True)
    broker_name = serializers.CharField(source="broker.name", read_only=True)

    class Meta:
        model = TradingAccount
        fields = ["id", "account_number", "broker_code", "broker_name", "is_active", "created_at"]
        read_only_fields = fields


class OrderCreateSerializer(serializers.Serializer):
    """Accounts and securities may be given by id OR by business key."""

    trading_account = serializers.IntegerField(required=False)
    account_number = serializers.CharField(required=False, max_length=30)
    security = serializers.IntegerField(required=False)
    symbol = serializers.CharField(required=False, max_length=20)
    request_id = serializers.CharField(required=False, max_length=64)
    authorization_token = serializers.CharField(required=False, write_only=True)
    order_type = serializers.ChoiceField(choices=Order.OrderType.choices)
    quantity = serializers.DecimalField(
        max_digits=18, decimal_places=4, min_value=Decimal("0.0001")
    )
    price = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )

    def validate(self, attrs):
        if "trading_account" not in attrs and "account_number" not in attrs:
            raise serializers.ValidationError(
                {"trading_account": "Provide trading_account or account_number."}
            )
        if "security" not in attrs and "symbol" not in attrs:
            raise serializers.ValidationError(
                {"security": "Provide security or symbol."}
            )
        return attrs


class OrderSerializer(serializers.ModelSerializer):
    account_number = serializers.CharField(
        source="trading_account.account_number", read_only=True
    )
    symbol = serializers.CharField(source="security.symbol", read_only=True)
    executed_quantity = serializers.DecimalField(
        max_digits=18, decimal_places=4, read_only=True
    )
    estimated_value = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "id", "account_number", "symbol", "order_type", "quantity",
            "price", "estimated_value", "executed_quantity", "status", "rejection_reason", "request_id",
            "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_estimated_value(self, obj) -> str:
        return str((obj.quantity * obj.price).quantize(TWO_PLACES))


class TradeSerializer(serializers.ModelSerializer):
    order_type = serializers.CharField(source="order.order_type", read_only=True)
    symbol = serializers.CharField(source="order.security.symbol", read_only=True)
    value = serializers.SerializerMethodField()

    class Meta:
        model = Trade
        fields = [
            "id", "order", "order_type", "symbol", "quantity",
            "execution_price", "value", "executed_at", "status",
        ]
        read_only_fields = fields

    def get_value(self, obj) -> str:
        return str((obj.quantity * obj.execution_price).quantize(TWO_PLACES))


class TransactionSerializer(serializers.ModelSerializer):
    order = serializers.IntegerField(source="trade.order_id", read_only=True)
    symbol = serializers.CharField(source="trade.order.security.symbol", read_only=True)

    class Meta:
        model = Transaction
        fields = [
            "id", "trade", "order", "symbol",
            "transaction_type", "amount", "status", "created_at",
        ]
        read_only_fields = fields
