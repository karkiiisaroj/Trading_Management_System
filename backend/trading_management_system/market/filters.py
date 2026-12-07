from django_filters import rest_framework as filters

from .models import MarketData


class MarketDataFilter(filters.FilterSet):
    from_date = filters.DateFilter(field_name="trading_date", lookup_expr="gte")
    to_date = filters.DateFilter(field_name="trading_date", lookup_expr="lte")

    class Meta:
        model = MarketData
        fields = []
