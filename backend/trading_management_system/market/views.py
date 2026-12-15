from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter
from rest_framework.generics import ListAPIView, RetrieveAPIView

from core.pagination import HistoricalDataPagination
from core.permissions import IsActiveInvestor

from .filters import MarketDataFilter
from .models import MarketData, Security
from .serializers import MarketDataSerializer, SecuritySerializer


def _with_last_close(queryset):
    """Adds last_close, close_date and previous_close without one query per row."""
    latest = MarketData.objects.filter(security=OuterRef("pk")).order_by("-trading_date")
    before = MarketData.objects.filter(
        security=OuterRef("pk"), trading_date__lt=OuterRef("close_date")
    ).order_by("-trading_date")
    return queryset.annotate(
        last_close=Subquery(latest.values("close_price")[:1]),
        close_date=Subquery(latest.values("trading_date")[:1]),
    ).annotate(previous_close=Subquery(before.values("close_price")[:1]))


def available_securities():
    return _with_last_close(
        Security.objects.filter(
            is_active=True, company__is_active=True
        ).select_related("company")
    )


class SecurityListView(ListAPIView):
    serializer_class = SecuritySerializer
    permission_classes = [IsActiveInvestor]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["security_type"]
    search_fields = ["symbol", "name"]

    def get_queryset(self):
        return available_securities().order_by("symbol")


class SecurityDetailView(RetrieveAPIView):
    serializer_class = SecuritySerializer
    permission_classes = [IsActiveInvestor]

    def get_queryset(self):
        return available_securities()


class MarketDataListView(ListAPIView):
    serializer_class = MarketDataSerializer
    permission_classes = [IsActiveInvestor]
    pagination_class = HistoricalDataPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = MarketDataFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MarketData.objects.none()
        security = get_object_or_404(available_securities(), pk=self.kwargs["security_id"])
        return MarketData.objects.filter(security=security)
