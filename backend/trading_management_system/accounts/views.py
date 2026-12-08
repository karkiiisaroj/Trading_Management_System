from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from core.permissions import IsActiveInvestor

from . import pin as pin_service
from .serializers import LoginSerializer, MeSerializer, SetPinSerializer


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
