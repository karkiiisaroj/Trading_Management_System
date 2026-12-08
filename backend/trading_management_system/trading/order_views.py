from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import pin as pin_service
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
        data = services.resolve_refs(investor, serializer.validated_data)

        # A retried request returns the original order without a new approval.
        existing = services.find_by_request_id(investor, data)
        if existing is not None:
            saved = services.investor_orders(investor).get(pk=existing.pk)
            return Response(OrderSerializer(saved).data, status=status.HTTP_200_OK)

        pin_service.consume(
            investor=investor,
            token=request.data.get("authorization_token"),
            order_fingerprint=pin_service.fingerprint(**_fingerprint_args(data)),
        )
        order, created = services.place_order(investor=investor, **data)
        saved = services.investor_orders(investor).get(pk=order.pk)
        return Response(
            OrderSerializer(saved).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


def _fingerprint_args(data):
    return {
        "trading_account": data["trading_account"],
        "security": data["security"],
        "order_type": data["order_type"],
        "quantity": data["quantity"],
        "price": data["price"],
    }


class AuthorizeInputSerializer(OrderCreateSerializer):
    pin = serializers.CharField(write_only=True, max_length=6)


class AuthorizeOutputSerializer(serializers.Serializer):
    authorization_token = serializers.CharField()
    expires_at = serializers.DateTimeField()


class OrderAuthorizeView(APIView):
    """Enter the trading PIN to get a single-use approval for exactly this order."""

    permission_classes = [IsActiveInvestor]
    serializer_class = AuthorizeInputSerializer

    @extend_schema(request=AuthorizeInputSerializer, responses=AuthorizeOutputSerializer)
    def post(self, request):
        serializer = AuthorizeInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        investor = _investor(request)
        data = services.resolve_refs(investor, serializer.validated_data)
        token, expires_at = pin_service.authorize_or_raise(
            investor=investor,
            pin=data["pin"],
            order_fingerprint=pin_service.fingerprint(**_fingerprint_args(data)),
        )
        return Response({"authorization_token": token, "expires_at": expires_at})


class OrderPreviewView(APIView):
    """Lets the investor review an order before confirming it (BR-I26)."""

    permission_classes = [IsActiveInvestor]
    serializer_class = OrderCreateSerializer

    def post(self, request):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        investor = _investor(request)
        data = services.resolve_refs(investor, serializer.validated_data)
        try:
            account, security = services.validate_order(investor=investor, **data)
        except services.RuleViolation as violation:
            # Preview never records anything.
            raise services.OrderRefused(
                {"code": violation.code, "detail": violation.message}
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
