from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Investor
from accounts.serializers import BrokerProfileSerializer
from core.permissions import IsActiveBroker
from market.serializers import SecuritySerializer
from trading.models import Order, Trade, TradingAccount, Transaction
from trading.order_serializers import TradeSerializer, TransactionSerializer
from trading.serializers import PortfolioSerializer
from trading.views import build_portfolio

from . import services
from .scope import assigned_investors, authorised_securities, managed_accounts
from .serializers import (
    BrokerAccountSerializer,
    BrokerDashboardSerializer,
    BrokerInvestorSerializer,
    BrokerOrderSerializer,
    ExecuteInputSerializer,
    RejectInputSerializer,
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
            }
        )


class ProfileView(APIView):
    permission_classes = [IsActiveBroker]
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


class InvestorDetailView(RetrieveAPIView):
    serializer_class = BrokerInvestorSerializer
    permission_classes = [IsActiveBroker]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Investor.objects.none()
        return assigned_investors(_broker(self.request))


class InvestorPortfolioView(APIView):
    permission_classes = [IsActiveBroker]

    @extend_schema(responses=PortfolioSerializer)
    def get(self, request, pk):
        investor = get_object_or_404(assigned_investors(_broker(request)), pk=pk)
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
        return authorised_securities(_broker(self.request)).order_by("symbol")


class OrderListView(ListAPIView):
    serializer_class = BrokerOrderSerializer
    permission_classes = [IsActiveBroker]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "order_type", "security", "trading_account"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        return services.managed_orders(_broker(self.request))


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


class TradeListView(ListAPIView):
    serializer_class = TradeSerializer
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
    serializer_class = TransactionSerializer
    permission_classes = [IsActiveBroker]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["transaction_type", "status"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Transaction.objects.none()
        return Transaction.objects.filter(
            trade__order__trading_account__in=managed_accounts(_broker(self.request))
        ).select_related("trade__order__security")
