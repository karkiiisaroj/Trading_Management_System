from decimal import Decimal

from django.db.models import OuterRef, Subquery
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsActiveInvestor
from market.models import MarketData

from .models import Holding
from .serializers import TWO_PLACES, HoldingSerializer, PortfolioSerializer


def investor_holdings(investor):
    latest = MarketData.objects.filter(security=OuterRef("security")).order_by(
        "-trading_date"
    )
    return (
        Holding.objects.filter(investor=investor, quantity__gt=0)
        .select_related("security")
        .annotate(
            last_close=Subquery(latest.values("close_price")[:1]),
            last_close_date=Subquery(latest.values("trading_date")[:1]),
        )
        .order_by("security__symbol")
    )


def build_portfolio(investor):
    holdings = list(investor_holdings(investor))
    total_invested = sum((h.quantity * h.average_cost for h in holdings), Decimal("0"))
    total_market_value = sum(
        (h.quantity * h.last_close for h in holdings if h.last_close is not None),
        Decimal("0"),
    )
    return {
        "holdings": HoldingSerializer(holdings, many=True).data,
        "summary": {
            "holding_count": len(holdings),
            "total_invested": str(total_invested.quantize(TWO_PLACES)),
            "total_market_value": str(total_market_value.quantize(TWO_PLACES)),
            "valuation_basis": "Last available historical close, not live prices.",
        },
    }


class HoldingListView(ListAPIView):
    serializer_class = HoldingSerializer
    permission_classes = [IsActiveInvestor]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Holding.objects.none()
        return investor_holdings(self.request.user.investor_profile)


class PortfolioView(APIView):
    permission_classes = [IsActiveInvestor]

    @extend_schema(responses=PortfolioSerializer)
    def get(self, request):
        return Response(build_portfolio(request.user.investor_profile))
