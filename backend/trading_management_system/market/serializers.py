from rest_framework import serializers

from .models import Company, MarketData, Security


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "sector"]


class SecuritySerializer(serializers.ModelSerializer):
    company = CompanySerializer(read_only=True)

    class Meta:
        model = Security
        fields = ["id", "symbol", "name", "security_type", "isin", "company"]


class MarketDataSerializer(serializers.ModelSerializer):
    class Meta:
        model = MarketData
        fields = [
            "id", "trading_date", "open_price", "high_price",
            "low_price", "close_price", "volume", "turnover",
        ]
