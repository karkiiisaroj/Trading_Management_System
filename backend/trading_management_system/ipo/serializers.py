from decimal import Decimal

from rest_framework import serializers

from .models import IPO, IPOApplication
from .services import is_open_for_applications


class IPOSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="security.symbol", read_only=True)
    open_for_applications = serializers.SerializerMethodField()

    class Meta:
        model = IPO
        fields = [
            "id", "issue_name", "symbol", "issue_price", "total_units",
            "minimum_units", "maximum_units", "opening_date", "closing_date",
            "status", "open_for_applications",
        ]
        read_only_fields = fields

    def get_open_for_applications(self, obj) -> bool:
        return is_open_for_applications(obj)


class IPOApplicationSerializer(serializers.ModelSerializer):
    issue_name = serializers.CharField(source="ipo.issue_name", read_only=True)
    amount_payable = serializers.SerializerMethodField()

    class Meta:
        model = IPOApplication
        fields = [
            "id", "ipo", "issue_name", "requested_units", "allotted_units",
            "amount_payable", "status", "applied_at", "processed_at",
        ]
        read_only_fields = fields

    def get_amount_payable(self, obj) -> str:
        return str((obj.requested_units * obj.ipo.issue_price).quantize(Decimal("0.01")))


class IPOApplyInputSerializer(serializers.Serializer):
    ipo = serializers.IntegerField()
    requested_units = serializers.IntegerField(min_value=1)
