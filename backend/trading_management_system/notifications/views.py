from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsActiveInvestor

from .models import Notification
from .serializers import (
    MarkAllReadResponseSerializer,
    NotificationSerializer,
    UnreadCountSerializer,
)


class NotificationListView(ListAPIView):
    serializer_class = NotificationSerializer
    permission_classes = [IsActiveInvestor]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["is_read", "notification_type"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return Notification.objects.filter(investor=self.request.user.investor_profile)


class NotificationMarkReadView(APIView):
    permission_classes = [IsActiveInvestor]
    serializer_class = NotificationSerializer

    def post(self, request, pk):
        notification = get_object_or_404(
            Notification, pk=pk, investor=request.user.investor_profile
        )
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data)


class NotificationMarkAllReadView(APIView):
    permission_classes = [IsActiveInvestor]

    @extend_schema(request=None, responses=MarkAllReadResponseSerializer)
    def post(self, request):
        updated = Notification.objects.filter(
            investor=request.user.investor_profile, is_read=False
        ).update(is_read=True)
        return Response({"marked_read": updated})


class UnreadCountView(APIView):
    permission_classes = [IsActiveInvestor]

    @extend_schema(responses=UnreadCountSerializer)
    def get(self, request):
        count = Notification.objects.filter(
            investor=request.user.investor_profile, is_read=False
        ).count()
        return Response({"unread": count})
