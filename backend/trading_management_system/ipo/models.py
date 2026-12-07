from django.db import models
from django.db.models import F, Q


class IPO(models.Model):
    class Status(models.TextChoices):
        UPCOMING = "UPCOMING", "Upcoming"
        OPEN = "OPEN", "Open"
        CLOSED = "CLOSED", "Closed"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    security = models.ForeignKey(
        "market.Security", on_delete=models.PROTECT, related_name="ipos"
    )
    issue_name = models.CharField(max_length=200)
    issue_price = models.DecimalField(max_digits=14, decimal_places=2)
    total_units = models.PositiveBigIntegerField()
    minimum_units = models.PositiveBigIntegerField()
    maximum_units = models.PositiveBigIntegerField()
    opening_date = models.DateField()
    closing_date = models.DateField()
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.UPCOMING
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "IPO"
        verbose_name_plural = "IPOs"
        ordering = ["-opening_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(issue_price__gt=0), name="ipo_price_positive"
            ),
            models.CheckConstraint(
                condition=Q(minimum_units__gt=0), name="ipo_min_units_positive"
            ),
            models.CheckConstraint(
                condition=Q(minimum_units__lte=F("maximum_units")),
                name="ipo_min_lte_max_units",
            ),
            models.CheckConstraint(
                condition=Q(maximum_units__lte=F("total_units")),
                name="ipo_max_lte_total_units",
            ),
            models.CheckConstraint(
                condition=Q(closing_date__gte=F("opening_date")),
                name="ipo_closing_after_opening",
            ),
        ]

    def __str__(self):
        return self.issue_name


class IPOApplication(models.Model):
    class Status(models.TextChoices):
        APPLIED = "APPLIED", "Applied"
        ALLOTTED = "ALLOTTED", "Allotted"
        PARTIALLY_ALLOTTED = "PARTIALLY_ALLOTTED", "Partially allotted"
        NOT_ALLOTTED = "NOT_ALLOTTED", "Not allotted"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    investor = models.ForeignKey(
        "accounts.Investor", on_delete=models.PROTECT, related_name="ipo_applications"
    )
    ipo = models.ForeignKey(IPO, on_delete=models.PROTECT, related_name="applications")
    requested_units = models.PositiveBigIntegerField()
    allotted_units = models.PositiveBigIntegerField(default=0)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.APPLIED
    )
    applied_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-applied_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["investor", "ipo"], name="unique_ipoapplication_investor_ipo"
            ),
            models.CheckConstraint(
                condition=Q(requested_units__gt=0),
                name="ipoapplication_requested_positive",
            ),
            models.CheckConstraint(
                condition=Q(allotted_units__lte=F("requested_units")),
                name="ipoapplication_allotted_lte_requested",
            ),
        ]

    def __str__(self):
        return f"{self.investor.client_id} -> {self.ipo.issue_name}"
