"""Trade-desk limits. These mirror the limits in the Flutter app (TradeLimits)."""
from decimal import Decimal

MAX_QUANTITY = Decimal("10000")
MAX_ORDER_VALUE = Decimal("2500000")
PRICE_BAND = Decimal("0.10")  # +/- 10% of the last close
MAX_ORDERS_PER_MINUTE = 5
MAX_OPEN_ORDERS = 20

# Trading PIN (mirrors the Flutter app)
from datetime import timedelta

PIN_MAX_ATTEMPTS = 3
PIN_LOCKOUT = timedelta(minutes=5)
AUTHORIZATION_TTL = timedelta(minutes=2)
