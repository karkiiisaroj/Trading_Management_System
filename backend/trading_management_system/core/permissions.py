from rest_framework.permissions import BasePermission

from accounts.models import User


class IsActiveInvestor(BasePermission):
    message = "Active investor access only."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.role == User.Role.INVESTOR):
            return False
        profile = getattr(user, "investor_profile", None)
        return bool(profile and profile.is_active)


class IsActiveBroker(BasePermission):
    message = "Active broker access only."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.role == User.Role.BROKER):
            return False
        profile = getattr(user, "broker_profile", None)
        return bool(profile and profile.is_active)
