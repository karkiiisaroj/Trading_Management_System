"""Create demo data for development: python manage.py seed_demo

Safe to run more than once. Development use only: it creates users with a
known password.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Broker, BrokerInvestorAssignment, Investor, User
from ipo.models import IPO
from market.models import BrokerSecurityAssignment, Company, MarketData, Security
from trading.models import TradingAccount


class Command(BaseCommand):
    help = "Create demo users, securities, market data, a trading account and an open IPO."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Demo@12345", help="Password for demo users.")

    @transaction.atomic
    def handle(self, *args, **options):
        password = options["password"]

        investor_user = self._user("investor1", User.Role.INVESTOR, password, "Demo", "Investor")
        broker_user = self._user("broker1", User.Role.BROKER, password, "Demo", "Broker")

        investor, _ = Investor.objects.get_or_create(
            client_id="INV001", defaults={"user": investor_user, "phone": "9800000001"}
        )
        broker, _ = Broker.objects.get_or_create(
            broker_code="BRK001",
            defaults={"user": broker_user, "name": "Demo Broker", "email": "broker@example.com"},
        )
        BrokerInvestorAssignment.objects.get_or_create(broker=broker, investor=investor)
        if not investor.pin_set:
            from django.contrib.auth.hashers import make_password
            investor.pin_hash = make_password("1234")  # demo only
            investor.save(update_fields=["pin_hash"])
        account, _ = TradingAccount.objects.get_or_create(
            account_number="ACC0001", defaults={"investor": investor, "broker": broker}
        )

        securities = []
        for reg, cname, symbol, sname, isin, base in [
            ("REG-001", "Demo Bank Ltd", "DBL", "Demo Bank Ltd Ordinary Shares", "NP0000000001", Decimal("500")),
            ("REG-002", "Demo Hydro Ltd", "DHL", "Demo Hydro Ltd Ordinary Shares", "NP0000000002", Decimal("320")),
        ]:
            company, _ = Company.objects.get_or_create(
                registration_number=reg, defaults={"name": cname, "sector": "Demo"}
            )
            security, _ = Security.objects.get_or_create(
                symbol=symbol, defaults={"company": company, "name": sname, "isin": isin}
            )
            BrokerSecurityAssignment.objects.get_or_create(broker=broker, security=security)
            securities.append(security)
            self._market_data(security, base)

        today = timezone.localdate()
        IPO.objects.get_or_create(
            issue_name="Demo Finance IPO",
            defaults={
                "security": securities[0],
                "issue_price": Decimal("100.00"),
                "total_units": 1_000_000,
                "minimum_units": 10,
                "maximum_units": 500,
                "opening_date": today - timedelta(days=1),
                "closing_date": today + timedelta(days=5),
                "status": IPO.Status.OPEN,
            },
        )

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"  investor login: investor1 / {password}")
        self.stdout.write(f"  broker login:   broker1 / {password}")
        self.stdout.write(f"  trading account id: {account.pk}; securities: {[s.pk for s in securities]}")

    def _user(self, username, role, password, first, last):
        user, created = User.objects.get_or_create(
            username=username,
            defaults={"role": role, "first_name": first, "last_name": last},
        )
        if created:
            user.set_password(password)
            user.save()
        return user

    def _market_data(self, security, base):
        today = timezone.localdate()
        for i in range(1, 6):
            day = today - timedelta(days=i)
            close = base + Decimal(i)
            MarketData.objects.get_or_create(
                security=security,
                trading_date=day,
                defaults={
                    "open_price": close - Decimal("2"),
                    "high_price": close + Decimal("5"),
                    "low_price": close - Decimal("6"),
                    "close_price": close,
                    "volume": 10000 * i,
                    "turnover": close * 10000 * i,
                },
            )
