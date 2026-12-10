from django.db import models
from django.db.models import F, Q


class Company(models.Model):
    name = models.CharField(max_length=200)
    registration_number = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    sector = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "companies"

    def __str__(self):
        return self.name


class Security(models.Model):
    class SecurityType(models.TextChoices):
        EQUITY = "EQUITY", "Equity"
        MUTUAL_FUND = "MUTUAL_FUND", "Mutual fund"
        BOND = "BOND", "Bond"
        OTHER = "OTHER", "Other"

    company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="securities"
    )
    symbol = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    security_type = models.CharField(
        max_length=20, choices=SecurityType.choices, default=SecurityType.EQUITY
    )
    isin = models.CharField(max_length=12, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "securities"

    def __str__(self):
        return self.symbol


class MarketData(models.Model):
    security = models.ForeignKey(
        Security, on_delete=models.PROTECT, related_name="market_data"
    )
    trading_date = models.DateField()
    open_price = models.DecimalField(max_digits=14, decimal_places=2)
    high_price = models.DecimalField(max_digits=14, decimal_places=2)
    low_price = models.DecimalField(max_digits=14, decimal_places=2)
    close_price = models.DecimalField(max_digits=14, decimal_places=2)
    volume = models.PositiveBigIntegerField()
    turnover = models.DecimalField(max_digits=20, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-trading_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["security", "trading_date"],
                name="unique_marketdata_security_date",
            ),
            models.CheckConstraint(
                condition=Q(open_price__gt=0)
                & Q(high_price__gt=0)
                & Q(low_price__gt=0)
                & Q(close_price__gt=0),
                name="marketdata_prices_positive",
            ),
            models.CheckConstraint(
                condition=Q(low_price__lte=F("high_price")),
                name="marketdata_low_lte_high",
            ),
        ]

    def __str__(self):
        return f"{self.security.symbol} {self.trading_date}"


class BrokerSecurityAssignment(models.Model):
    broker = models.ForeignKey(
        "accounts.Broker", on_delete=models.PROTECT, related_name="security_assignments"
    )
    security = models.ForeignKey(
        Security, on_delete=models.PROTECT, related_name="broker_assignments"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["broker", "security"],
                name="unique_broker_security_assignment",
            )
        ]

    def __str__(self):
        return f"{self.broker.broker_code} -> {self.security.symbol}"


class ImportRun(models.Model):
    """One run of the market-data import, kept as a history of what happened."""

    class Status(models.TextChoices):
        SUCCESS = "SUCCESS", "Success"
        PARTIAL = "PARTIAL", "Partial (some rows skipped)"
        FAILED = "FAILED", "Failed (nothing saved)"

    source = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=Status.choices, blank=True)
    inserted = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    unchanged = models.PositiveIntegerField(default=0)
    skipped = models.PositiveIntegerField(default=0)
    message = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]

    def __str__(self):
        return f"{self.started_at:%Y-%m-%d %H:%M} {self.source} {self.status}"
