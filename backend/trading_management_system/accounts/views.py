from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from core.permissions import IsActiveInvestor

from . import pin as pin_service
from drf_spectacular.utils import extend_schema

from .serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    MeSerializer,
    SetPinSerializer,
    TokenPairSerializer,
)


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class LogoutView(APIView):
    serializer_class = LogoutSerializer

    def post(self, request):
        refresh = request.data.get("refresh")
        if not refresh:
            return Response(
                {"detail": "The refresh token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            RefreshToken(refresh).blacklist()
        except TokenError:
            return Response(
                {"detail": "Invalid or expired token."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_205_RESET_CONTENT)


class MeView(APIView):
    serializer_class = MeSerializer

    def get(self, request):
        return Response(MeSerializer(request.user).data)


class SetPinView(APIView):
    """Set or change the trading PIN. Needs the account password."""

    permission_classes = [IsActiveInvestor]
    serializer_class = SetPinSerializer

    def post(self, request):
        serializer = SetPinSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pin_service.set_pin(
            investor=request.user.investor_profile,
            user=request.user,
            password=serializer.validated_data["password"],
            new_pin=serializer.validated_data["new_pin"],
        )
        return Response({"detail": "Trading PIN saved."})


class ChangePasswordView(APIView):
    """Any signed-in user changes their own password.

    Every other session is signed out: all refresh tokens are blacklisted and a
    fresh pair is returned for the device that made the request.
    """

    serializer_class = ChangePasswordSerializer

    @extend_schema(request=ChangePasswordSerializer, responses=TokenPairSerializer)
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(serializer.validated_data["current_password"]):
            return Response(
                {"current_password": ["The current password is incorrect."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        new_password = serializer.validated_data["new_password"]
        try:
            validate_password(new_password, user)
        except DjangoValidationError as error:
            return Response(
                {"new_password": list(error.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.set_password(new_password)
        user.save(update_fields=["password"])

        for outstanding in OutstandingToken.objects.filter(user=user):
            try:
                RefreshToken(outstanding.token).blacklist()
            except TokenError:
                pass  # already blacklisted or expired

        token = LoginSerializer.get_token(user)
        return Response({"access": str(token.access_token), "refresh": str(token)})
