from django.urls import path

from .order_views import (
    OrderAuthorizeView,
    OrderCancelView,
    OrderDetailView,
    OrderListCreateView,
    OrderPreviewView,
    TradeListView,
    TradingAccountListView,
    TransactionListView,
)
from .views import HoldingListView, PortfolioView

urlpatterns = [
    path("holdings/", HoldingListView.as_view(), name="holding-list"),
    path("portfolio/", PortfolioView.as_view(), name="portfolio"),
    path("accounts/", TradingAccountListView.as_view(), name="account-list"),
    path("orders/", OrderListCreateView.as_view(), name="order-list"),
    path("orders/authorize/", OrderAuthorizeView.as_view(), name="order-authorize"),
    path("orders/preview/", OrderPreviewView.as_view(), name="order-preview"),
    path("orders/<int:pk>/", OrderDetailView.as_view(), name="order-detail"),
    path("orders/<int:pk>/cancel/", OrderCancelView.as_view(), name="order-cancel"),
    path("trades/", TradeListView.as_view(), name="trade-list"),
    path("transactions/", TransactionListView.as_view(), name="transaction-list"),
]
