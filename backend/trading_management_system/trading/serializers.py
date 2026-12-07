from decimal import Decimal
from typing import Optional

from rest_framework import serializers

from .models import Holding

TWO_PLACES = Decimal("0.01")


class HoldingSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="security.symbol", read_only=True)
    security_name = serializers.CharField(source="security.name", read_only=True)
    invested_value = serializers.SerializerMethodField()
    last_close = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True, allow_null=True
    )
    last_close_date = serializers.DateField(read_only=True, allow_null=True)
    market_value = serializers.SerializerMethodField()

    class Meta:
        model = Holding
        fields = [
            "id", "symbol", "security_name", "quantity", "average_cost",
            "invested_value", "last_close", "last_close_date",
            "market_value", "updated_at",
        ]

    def get_invested_value(self, obj) -> str:
        return str((obj.quantity * obj.average_cost).quantize(TWO_PLACES))

    def get_market_value(self, obj) -> Optional[str]:
        if obj.last_close is None:
            return None
        return str((obj.quantity * obj.last_close).quantize(TWO_PLACES))


class PortfolioSummarySerializer(serializers.Serializer):
    holding_count = serializers.IntegerField()
    total_invested = serializers.CharField()
    total_market_value = serializers.CharField()
    valuation_basis = serializers.CharField()


class PortfolioSerializer(serializers.Serializer):
    holdings = HoldingSerializer(many=True)
    summary = PortfolioSummarySerializer()
