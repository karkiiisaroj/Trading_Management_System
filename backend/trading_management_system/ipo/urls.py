from django.urls import path

from .views import IPOApplicationListCreateView, IPODetailView, IPOListView

urlpatterns = [
    path("", IPOListView.as_view(), name="ipo-list"),
    path("applications/", IPOApplicationListCreateView.as_view(), name="ipo-application-list"),
    path("<int:pk>/", IPODetailView.as_view(), name="ipo-detail"),
]
