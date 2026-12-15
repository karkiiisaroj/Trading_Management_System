from rest_framework import serializers

from .models import Company, MarketData, Security


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "sector"]


class SecuritySerializer(serializers.ModelSerializer):
    company = CompanySerializer(read_only=True)
    last_close = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True, allow_null=True, default=None
    )
    close_date = serializers.DateField(read_only=True, allow_null=True, default=None)
    change_percent = serializers.SerializerMethodField()

    class Meta:
        model = Security
        fields = [
            "id", "symbol", "name", "security_type", "isin", "company",
            "last_close", "close_date", "change_percent", "is_active",
        ]

    def get_change_percent(self, obj) -> float | None:
        """Change of the last close against the close before it, in percent."""
        last = getattr(obj, "last_close", None)
        previous = getattr(obj, "previous_close", None)
        if not last or not previous:
            return None
        return round(float((last - previous) / previous * 100), 2)


class MarketDataSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="security.symbol", read_only=True)

    class Meta:
        model = MarketData
        fields = [
            "id", "symbol", "trading_date", "open_price", "high_price",
            "low_price", "close_price", "volume", "turnover",
        ]
