from django.db import models
from django.db.models import Q
from django.utils import timezone


class TradingAccount(models.Model):
    investor = models.ForeignKey(
        "accounts.Investor", on_delete=models.PROTECT, related_name="trading_accounts"
    )
    broker = models.ForeignKey(
        "accounts.Broker", on_delete=models.PROTECT, related_name="trading_accounts"
    )
    account_number = models.CharField(max_length=30, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.account_number


class Holding(models.Model):
    investor = models.ForeignKey(
        "accounts.Investor", on_delete=models.PROTECT, related_name="holdings"
    )
    security = models.ForeignKey(
        "market.Security", on_delete=models.PROTECT, related_name="holdings"
    )
    quantity = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    average_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["investor", "security"], name="unique_holding_investor_security"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=0), name="holding_quantity_not_negative"
            ),
        ]

    def __str__(self):
        return f"{self.investor.client_id} {self.security.symbol} x {self.quantity}"


class Order(models.Model):
    class OrderType(models.TextChoices):
        BUY = "BUY", "Buy"
        SELL = "SELL", "Sell"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUBMITTED = "SUBMITTED", "Submitted"
        EXECUTED = "EXECUTED", "Executed"
        PARTIALLY_EXECUTED = "PARTIALLY_EXECUTED", "Partially executed"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    trading_account = models.ForeignKey(
        TradingAccount, on_delete=models.PROTECT, related_name="orders"
    )
    security = models.ForeignKey(
        "market.Security", on_delete=models.PROTECT, related_name="orders"
    )
    order_type = models.CharField(max_length=4, choices=OrderType.choices)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    price = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    # Client-supplied key so a retried request never creates a duplicate order.
    request_id = models.CharField(max_length=64, null=True, blank=True)
    # Why the order was rejected (by a trade-desk rule or by the broker).
    rejection_reason = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["trading_account", "request_id"],
                condition=Q(request_id__isnull=False),
                name="order_request_id_unique_per_account",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="order_quantity_positive"
            ),
            models.CheckConstraint(
                condition=Q(price__gt=0), name="order_price_positive"
            ),
        ]

    def __str__(self):
        return f"{self.order_type} {self.quantity} {self.security.symbol} @ {self.price}"


class Trade(models.Model):
    class Status(models.TextChoices):
        EXECUTED = "EXECUTED", "Executed"
        SETTLED = "SETTLED", "Settled"
        FAILED = "FAILED", "Failed"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="trades")
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    execution_price = models.DecimalField(max_digits=14, decimal_places=2)
    executed_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.EXECUTED
    )

    class Meta:
        ordering = ["-executed_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="trade_quantity_positive"
            ),
            models.CheckConstraint(
                condition=Q(execution_price__gt=0), name="trade_price_positive"
            ),
        ]

    def __str__(self):
        return f"Trade {self.pk} for order {self.order_id}"


class Transaction(models.Model):
    class TransactionType(models.TextChoices):
        BUY = "BUY", "Buy"
        SELL = "SELL", "Sell"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    trade = models.OneToOneField(
        Trade, on_delete=models.PROTECT, related_name="transaction"
    )
    transaction_type = models.CharField(max_length=4, choices=TransactionType.choices)
    amount = models.DecimalField(max_digits=20, decimal_places=2)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0), name="transaction_amount_not_negative"
            )
        ]

    def __str__(self):
        return f"{self.transaction_type} {self.amount}"
