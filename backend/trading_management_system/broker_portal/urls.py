from django.urls import path

from .views import (
    AccountListView,
    DashboardView,
    InvestorDetailView,
    InvestorListView,
    InvestorPortfolioView,
    OrderDetailView,
    OrderExecuteView,
    OrderListView,
    OrderRejectView,
    OrderSubmitView,
    ProfileView,
    SecurityListView,
    TradeListView,
    TransactionListView,
)

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="broker-dashboard"),
    path("profile/", ProfileView.as_view(), name="broker-profile"),
    path("investors/", InvestorListView.as_view(), name="broker-investors"),
    path("investors/<int:pk>/", InvestorDetailView.as_view(), name="broker-investor-detail"),
    path("investors/<int:pk>/portfolio/", InvestorPortfolioView.as_view(), name="broker-investor-portfolio"),
    path("accounts/", AccountListView.as_view(), name="broker-accounts"),
    path("securities/", SecurityListView.as_view(), name="broker-securities"),
    path("orders/", OrderListView.as_view(), name="broker-orders"),
    path("orders/<int:pk>/", OrderDetailView.as_view(), name="broker-order-detail"),
    path("orders/<int:pk>/submit/", OrderSubmitView.as_view(), name="broker-order-submit"),
    path("orders/<int:pk>/reject/", OrderRejectView.as_view(), name="broker-order-reject"),
    path("orders/<int:pk>/execute/", OrderExecuteView.as_view(), name="broker-order-execute"),
    path("trades/", TradeListView.as_view(), name="broker-trades"),
    path("transactions/", TransactionListView.as_view(), name="broker-transactions"),
]
