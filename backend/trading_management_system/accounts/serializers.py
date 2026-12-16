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
            # Inactive brokers may sign in so the app can show their status;
            # IsActiveBroker still blocks every action except the profile.
            if getattr(user, "broker_profile", None) is None:
                raise AuthenticationFailed("No broker profile exists for this user.")

        data["role"] = user.role
        return data


class InvestorProfileSerializer(serializers.ModelSerializer):
    pin_set = serializers.BooleanField(read_only=True)

    class Meta:
        model = Investor
        fields = ["client_id", "phone", "is_active", "pin_set", "created_at"]


class BrokerProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    assigned_investors = serializers.SerializerMethodField()

    class Meta:
        model = Broker
        fields = [
            "broker_code", "name", "username", "phone", "email",
            "assigned_investors", "is_active", "created_at",
        ]

    def get_assigned_investors(self, obj) -> int:
        return obj.investor_assignments.filter(is_active=True).count()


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


class SetPinSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)
    new_pin = serializers.CharField(write_only=True, max_length=6)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
