from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        INVESTOR = "INVESTOR", "Investor"
        BROKER = "BROKER", "Broker"
        ADMIN = "ADMIN", "Administrator"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.ADMIN)

    def __str__(self):
        return f"{self.username} ({self.role})"


class Investor(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="investor_profile",
    )
    client_id = models.CharField(max_length=20, unique=True)
    phone = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Trading PIN: stored hashed, never readable.
    pin_hash = models.CharField(max_length=128, blank=True, editable=False)
    pin_failed_attempts = models.PositiveSmallIntegerField(default=0, editable=False)
    pin_locked_until = models.DateTimeField(null=True, blank=True, editable=False)

    @property
    def pin_set(self):
        return bool(self.pin_hash)

    def clean(self):
        if self.user_id and self.user.role != User.Role.INVESTOR:
            raise ValidationError({"user": "The linked user must have the INVESTOR role."})

    def __str__(self):
        return self.client_id


class Broker(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="broker_profile",
    )
    broker_code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.user_id and self.user.role != User.Role.BROKER:
            raise ValidationError({"user": "The linked user must have the BROKER role."})

    def __str__(self):
        return f"{self.broker_code} - {self.name}"


class BrokerInvestorAssignment(models.Model):
    broker = models.ForeignKey(
        Broker, on_delete=models.PROTECT, related_name="investor_assignments"
    )
    investor = models.ForeignKey(
        Investor, on_delete=models.PROTECT, related_name="broker_assignments"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["broker", "investor"],
                name="unique_broker_investor_assignment",
            )
        ]

    def __str__(self):
        return f"{self.broker.broker_code} -> {self.investor.client_id}"


class PinApproval(models.Model):
    """A single-use approval for one specific order, issued after a correct PIN."""

    investor = models.ForeignKey(
        Investor, on_delete=models.CASCADE, related_name="pin_approvals"
    )
    token_hash = models.CharField(max_length=64, unique=True)
    fingerprint = models.CharField(max_length=200)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Approval for {self.investor.client_id} ({self.created_at:%Y-%m-%d %H:%M})"
