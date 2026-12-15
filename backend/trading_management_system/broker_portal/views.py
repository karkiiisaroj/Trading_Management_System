from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Investor
from accounts.serializers import BrokerProfileSerializer
from core.permissions import IsActiveBroker, IsBrokerUser
from market.serializers import SecuritySerializer
from trading.models import Order, Trade, TradingAccount, Transaction
from market.models import MarketData
from market.views import _with_last_close
from market.serializers import MarketDataSerializer
from core.pagination import HistoricalDataPagination
from market.filters import MarketDataFilter
from trading.serializers import PortfolioSerializer
from trading.views import build_portfolio

from . import services
from .models import BrokerActivity
from .scope import assigned_investors, authorised_securities, managed_accounts
from .serializers import (
    BrokerAccountSerializer,
    BrokerDashboardSerializer,
    BrokerInvestorSerializer,
    BrokerActivitySerializer,
    BrokerNotificationSerializer,
    BrokerOrderSerializer,
    BrokerTradeSerializer,
    BrokerTransactionSerializer,
    ExecuteInputSerializer,
    RejectInputSerializer,
    StatusUpdateSerializer,
)


def _broker(request):
    return request.user.broker_profile


class DashboardView(APIView):
    permission_classes = [IsActiveBroker]

    @extend_schema(responses=BrokerDashboardSerializer)
    def get(self, request):
        broker = _broker(request)
        accounts = managed_accounts(broker)
        orders = Order.objects.filter(trading_account__in=accounts)
        today = timezone.localdate()
        return Response(
            {
                "investors": assigned_investors(broker).count(),
                "trading_accounts": accounts.count(),
                "pending_orders": orders.filter(status=Order.Status.PENDING).count(),
                "submitted_orders": orders.filter(status=Order.Status.SUBMITTED).count(),
                "trades_today": Trade.objects.filter(
                    order__trading_account__in=accounts, executed_at__date=today
                ).count(),
                "securities": authorised_securities(broker).count(),
            }
        )


class ProfileView(APIView):
    permission_classes = [IsBrokerUser]
    serializer_class = BrokerProfileSerializer

    def get(self, request):
        return Response(BrokerProfileSerializer(_broker(request)).data)


class InvestorListView(ListAPIView):
    serializer_class = BrokerInvestorSerializer
    permission_classes = [IsActiveBroker]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Investor.objects.none()
        return assigned_investors(_broker(self.request)).order_by("client_id")


def _find_investor(broker, ref):
    """ref is a client_id (e.g. INV001) or a numeric id; scoped to the broker."""
    qs = assigned_investors(broker)
    found = qs.filter(client_id=ref).first()
    if found is None and str(ref).isdigit():
        found = qs.filter(pk=int(ref)).first()
    if found is None:
        raise Http404
    return found


class InvestorDetailView(APIView):
    permission_classes = [IsActiveBroker]

    @extend_schema(responses=BrokerInvestorSerializer)
    def get(self, request, ref):
        investor = _find_investor(_broker(request), ref)
        return Response(
            BrokerInvestorSerializer(investor, context={"request": request}).data
        )


class InvestorPortfolioView(APIView):
    permission_classes = [IsActiveBroker]

    @extend_schema(responses=PortfolioSerializer)
    def get(self, request, ref):
        investor = _find_investor(_broker(request), ref)
        return Response(build_portfolio(investor))


class AccountListView(ListAPIView):
    serializer_class = BrokerAccountSerializer
    permission_classes = [IsActiveBroker]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["is_active"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return TradingAccount.objects.none()
        return managed_accounts(_broker(self.request)).order_by("account_number")


class SecurityListView(ListAPIView):
    serializer_class = SecuritySerializer
    permission_classes = [IsActiveBroker]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            from market.models import Security
            return Security.objects.none()
        return _with_last_close(authorised_securities(_broker(self.request))).order_by("symbol")


class OrderListView(ListAPIView):
    serializer_class = BrokerOrderSerializer
    permission_classes = [IsActiveBroker]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "order_type", "security", "trading_account"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        queryset = services.managed_orders(_broker(self.request))
        client_id = self.request.query_params.get("client_id")
        if client_id:
            queryset = queryset.filter(trading_account__investor__client_id=client_id)
        return queryset


class OrderDetailView(RetrieveAPIView):
    serializer_class = BrokerOrderSerializer
    permission_classes = [IsActiveBroker]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        return services.managed_orders(_broker(self.request))


class OrderSubmitView(APIView):
    permission_classes = [IsActiveBroker]
    serializer_class = BrokerOrderSerializer

    def post(self, request, pk):
        broker = _broker(request)
        services.submit_order(broker=broker, order_id=pk)
        return Response(BrokerOrderSerializer(services.managed_orders(broker).get(pk=pk)).data)


class OrderRejectView(APIView):
    permission_classes = [IsActiveBroker]
    serializer_class = RejectInputSerializer

    def post(self, request, pk):
        broker = _broker(request)
        serializer = RejectInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.reject_order(
            broker=broker,
            order_id=pk,
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(BrokerOrderSerializer(services.managed_orders(broker).get(pk=pk)).data)


class OrderExecuteView(APIView):
    permission_classes = [IsActiveBroker]
    serializer_class = ExecuteInputSerializer

    def post(self, request, pk):
        broker = _broker(request)
        serializer = ExecuteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.execute_order(
            broker=broker,
            order_id=pk,
            quantity=serializer.validated_data.get("quantity"),
            execution_price=serializer.validated_data.get("execution_price"),
        )
        return Response(BrokerOrderSerializer(services.managed_orders(broker).get(pk=pk)).data)


class OrderStatusView(APIView):
    """Move an order to a new status in one call (the app's status dialog)."""

    permission_classes = [IsActiveBroker]
    serializer_class = StatusUpdateSerializer

    @extend_schema(request=StatusUpdateSerializer, responses=BrokerOrderSerializer)
    def post(self, request, pk):
        broker = _broker(request)
        serializer = StatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services.apply_status(
            broker=broker, order_id=pk, new_status=data["status"],
            reason=data.get("reason", ""), quantity=data.get("quantity"),
            execution_price=data.get("execution_price"),
        )
        return Response(BrokerOrderSerializer(services.managed_orders(broker).get(pk=pk)).data)


class TradeListView(ListAPIView):
    serializer_class = BrokerTradeSerializer
    permission_classes = [IsActiveBroker]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["order", "status"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Trade.objects.none()
        return Trade.objects.filter(
            order__trading_account__in=managed_accounts(_broker(self.request))
        ).select_related("order__security")


class TransactionListView(ListAPIView):
    serializer_class = BrokerTransactionSerializer
    permission_classes = [IsActiveBroker]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["transaction_type", "status"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Transaction.objects.none()
        return Transaction.objects.filter(
            trade__order__trading_account__in=managed_accounts(_broker(self.request))
        ).select_related("trade__order__security")


class SecurityMarketDataView(ListAPIView):
    """Historical prices for a security this broker is authorised to trade."""

    serializer_class = MarketDataSerializer
    permission_classes = [IsActiveBroker]
    pagination_class = HistoricalDataPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = MarketDataFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MarketData.objects.none()
        security = get_object_or_404(
            authorised_securities(_broker(self.request)), pk=self.kwargs["security_id"]
        )
        return MarketData.objects.filter(security=security)


class ActivityListView(ListAPIView):
    serializer_class = BrokerActivitySerializer
    permission_classes = [IsActiveBroker]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["action", "order"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return BrokerActivity.objects.none()
        return BrokerActivity.objects.filter(broker=_broker(self.request)).select_related(
            "order__trading_account__investor"
        )


class NotificationListView(APIView):
    """Broker alerts, built from live data (the ERD has no broker notification table)."""

    permission_classes = [IsActiveBroker]

    @extend_schema(responses=BrokerNotificationSerializer(many=True))
    def get(self, request):
        accounts = managed_accounts(_broker(request))
        items = []
        pending = (
            Order.objects.filter(trading_account__in=accounts, status=Order.Status.PENDING)
            .select_related("trading_account__investor", "security")
            .order_by("-created_at")[:25]
        )
        for o in pending:
            items.append({
                "kind": "ORDER",
                "title": "New order waiting",
                "message": f"{o.trading_account.investor.client_id}: {o.order_type} "
                           f"{o.quantity:f} {o.security.symbol} @ {o.price}",
                "time": o.created_at,
            })
        for t in (
            Trade.objects.filter(order__trading_account__in=accounts)
            .select_related("order__trading_account__investor", "order__security")
            .order_by("-executed_at")[:25]
        ):
            items.append({
                "kind": "TRADE",
                "title": "Trade executed",
                "message": f"{t.order.trading_account.investor.client_id}: "
                           f"{t.quantity:f} {t.order.security.symbol} @ {t.execution_price}",
                "time": t.executed_at,
            })
        items.sort(key=lambda i: i["time"], reverse=True)
        return Response(BrokerNotificationSerializer(items[:30], many=True).data)


class MarketDataListView(ListAPIView):
    """Price history of every security this broker is authorised for."""

    serializer_class = MarketDataSerializer
    permission_classes = [IsActiveBroker]
    pagination_class = HistoricalDataPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = MarketDataFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MarketData.objects.none()
        queryset = MarketData.objects.filter(
            security__in=authorised_securities(_broker(self.request))
        ).select_related("security")
        symbol = self.request.query_params.get("symbol")
        if symbol:
            queryset = queryset.filter(security__symbol__iexact=symbol)
        return queryset.order_by("-trading_date", "security__symbol")
