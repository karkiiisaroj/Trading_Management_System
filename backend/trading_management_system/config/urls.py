from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/v1/auth/", include("accounts.urls")),
    path("api/v1/market/", include("market.urls")),
    path("api/v1/trading/", include("trading.urls")),
    path("api/v1/ipo/", include("ipo.urls")),
    path("api/v1/notifications/", include("notifications.urls")),
    path("api/v1/broker/", include("broker_portal.urls")),
]
