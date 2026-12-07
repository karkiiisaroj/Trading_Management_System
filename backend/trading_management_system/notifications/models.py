from django.db import models


class Notification(models.Model):
    class NotificationType(models.TextChoices):
        ORDER = "ORDER", "Order"
        TRADE = "TRADE", "Trade"
        IPO = "IPO", "IPO"
        TRANSACTION = "TRANSACTION", "Transaction"
        SYSTEM = "SYSTEM", "System"

    investor = models.ForeignKey(
        "accounts.Investor", on_delete=models.CASCADE, related_name="notifications"
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=12, choices=NotificationType.choices, default=NotificationType.SYSTEM
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.investor.client_id}: {self.title}"
