from django.db import models


class BrokerActivity(models.Model):
    """Audit trail of what a broker did to an order (submit, reject, execute)."""

    class Action(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Order submitted"
        REJECTED = "REJECTED", "Order rejected"
        EXECUTED = "EXECUTED", "Trade executed"
        CANCELLED = "CANCELLED", "Order cancelled"

    broker = models.ForeignKey(
        "accounts.Broker", on_delete=models.PROTECT, related_name="activities"
    )
    order = models.ForeignKey(
        "trading.Order", on_delete=models.PROTECT, related_name="broker_activities"
    )
    action = models.CharField(max_length=12, choices=Action.choices)
    details = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "broker activities"

    def __str__(self):
        return f"{self.broker.broker_code} {self.action} order #{self.order_id}"
