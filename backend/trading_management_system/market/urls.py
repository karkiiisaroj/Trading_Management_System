from django.urls import path

from .views import MarketDataListView, SecurityDetailView, SecurityListView

urlpatterns = [
    path("securities/", SecurityListView.as_view(), name="security-list"),
    path("securities/<int:pk>/", SecurityDetailView.as_view(), name="security-detail"),
    path(
        "securities/<int:security_id>/market-data/",
        MarketDataListView.as_view(),
        name="security-market-data",
    ),
]
