from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsActiveInvestor

from . import services
from .models import Order, Trade, TradingAccount, Transaction
from .order_serializers import (
    TWO_PLACES,
    OrderCreateSerializer,
    OrderSerializer,
    TradeSerializer,
    TradingAccountSerializer,
    TransactionSerializer,
)


def _investor(request):
    return request.user.investor_profile


class TradingAccountListView(ListAPIView):
    serializer_class = TradingAccountSerializer
    permission_classes = [IsActiveInvestor]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return TradingAccount.objects.none()
        return TradingAccount.objects.filter(
            investor=_investor(self.request)
        ).select_related("broker")


class OrderListCreateView(ListCreateAPIView):
    permission_classes = [IsActiveInvestor]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "order_type", "security"]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return OrderCreateSerializer
        return OrderSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        return services.investor_orders(_investor(self.request))

    def create(self, request, *args, **kwargs):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        investor = _investor(request)
        order = services.place_order(investor=investor, **serializer.validated_data)
        saved = services.investor_orders(investor).get(pk=order.pk)
        return Response(OrderSerializer(saved).data, status=status.HTTP_201_CREATED)


class OrderPreviewView(APIView):
    """Lets the investor review an order before confirming it (BR-I26)."""

    permission_classes = [IsActiveInvestor]
    serializer_class = OrderCreateSerializer

    def post(self, request):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        account, security = services.validate_order(
            investor=_investor(request), **data
        )
        return Response(
            {
                "trading_account": account.account_number,
                "broker": account.broker.name,
                "symbol": security.symbol,
                "security_name": security.name,
                "order_type": data["order_type"],
                "quantity": str(data["quantity"]),
                "price": str(data["price"]),
                "estimated_value": str((data["quantity"] * data["price"]).quantize(TWO_PLACES)),
                "note": "Preview only. No order has been placed.",
            }
        )


class OrderDetailView(RetrieveAPIView):
    serializer_class = OrderSerializer
    permission_classes = [IsActiveInvestor]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        return services.investor_orders(_investor(self.request))


class OrderCancelView(APIView):
    permission_classes = [IsActiveInvestor]
    serializer_class = OrderSerializer

    def post(self, request, pk):
        investor = _investor(request)
        services.cancel_order(investor=investor, order_id=pk)
        saved = services.investor_orders(investor).get(pk=pk)
        return Response(OrderSerializer(saved).data)


class TradeListView(ListAPIView):
    serializer_class = TradeSerializer
    permission_classes = [IsActiveInvestor]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["order", "status"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Trade.objects.none()
        return Trade.objects.filter(
            order__trading_account__investor=_investor(self.request)
        ).select_related("order__security")


class TransactionListView(ListAPIView):
    serializer_class = TransactionSerializer
    permission_classes = [IsActiveInvestor]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["transaction_type", "status"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Transaction.objects.none()
        return Transaction.objects.filter(
            trade__order__trading_account__investor=_investor(self.request)
        ).select_related("trade__order__security")
