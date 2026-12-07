from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import Broker, Investor, User


class LoginSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        user = self.user

        if user.role == User.Role.INVESTOR:
            profile = getattr(user, "investor_profile", None)
            if profile is None or not profile.is_active:
                raise AuthenticationFailed("This investor account is not active.")
        elif user.role == User.Role.BROKER:
            profile = getattr(user, "broker_profile", None)
            if profile is None or not profile.is_active:
                raise AuthenticationFailed("This broker account is not active.")

        data["role"] = user.role
        return data


class InvestorProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Investor
        fields = ["client_id", "phone", "is_active", "created_at"]


class BrokerProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Broker
        fields = ["broker_code", "name", "phone", "email", "is_active", "created_at"]


class MeSerializer(serializers.ModelSerializer):
    investor = InvestorProfileSerializer(
        source="investor_profile", read_only=True, allow_null=True
    )
    broker = BrokerProfileSerializer(
        source="broker_profile", read_only=True, allow_null=True
    )

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name",
            "email", "role", "investor", "broker",
        ]
