from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveAPIView
from rest_framework.response import Response

from core.permissions import IsActiveInvestor

from . import services
from .models import IPO, IPOApplication
from .serializers import (
    IPOApplicationSerializer,
    IPOApplyInputSerializer,
    IPOSerializer,
)


class IPOListView(ListAPIView):
    serializer_class = IPOSerializer
    permission_classes = [IsActiveInvestor]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status"]
    queryset = IPO.objects.select_related("security")


class IPODetailView(RetrieveAPIView):
    serializer_class = IPOSerializer
    permission_classes = [IsActiveInvestor]
    queryset = IPO.objects.select_related("security")


class IPOApplicationListCreateView(ListCreateAPIView):
    permission_classes = [IsActiveInvestor]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "ipo"]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return IPOApplyInputSerializer
        return IPOApplicationSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return IPOApplication.objects.none()
        return IPOApplication.objects.filter(
            investor=self.request.user.investor_profile
        ).select_related("ipo")

    def create(self, request, *args, **kwargs):
        serializer = IPOApplyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = services.apply_to_ipo(
            investor=request.user.investor_profile,
            ipo_id=serializer.validated_data["ipo"],
            requested_units=serializer.validated_data["requested_units"],
        )
        return Response(
            IPOApplicationSerializer(application).data, status=status.HTTP_201_CREATED
        )
