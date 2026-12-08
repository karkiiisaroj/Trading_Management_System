from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from datetime import timedelta

from django.utils import timezone
from rest_framework import status as http
from rest_framework.exceptions import APIException, NotFound, Throttled, ValidationError

from market.models import BrokerSecurityAssignment, MarketData, Security
from notifications.models import Notification

from . import limits
from .models import Holding, Order, TradingAccount

OPEN_STATUSES = [
    Order.Status.PENDING,
    Order.Status.SUBMITTED,
    Order.Status.PARTIALLY_EXECUTED,
]
CANCELLABLE_STATUSES = [Order.Status.PENDING, Order.Status.SUBMITTED]
QTY_FIELD = DecimalField(max_digits=18, decimal_places=4)


def investor_orders(investor):
    """The investor's own orders, each with its executed quantity."""
    return (
        Order.objects.filter(trading_account__investor=investor)
        .select_related("trading_account", "security")
        .annotate(
            executed_quantity=Coalesce(
                Sum("trades__quantity"), Value(Decimal("0")), output_field=QTY_FIELD
            )
        )
    )


def _reserved_sell_quantity(investor, security):
    """Quantity already committed to open SELL orders for this security."""
    open_sells = Order.objects.filter(
        trading_account__investor=investor,
        security=security,
        order_type=Order.OrderType.SELL,
        status__in=OPEN_STATUSES,
    ).annotate(
        executed=Coalesce(
            Sum("trades__quantity"), Value(Decimal("0")), output_field=QTY_FIELD
        )
    )
    return sum((o.quantity - o.executed for o in open_sells), Decimal("0"))


class RuleViolation(Exception):
    """A business rule refused the order; it is recorded as a REJECTED order."""

    def __init__(self, code, message, field="detail"):
        super().__init__(message)
        self.code, self.message, self.field = code, message, field


class OrderRefused(APIException):
    """HTTP 422. Carries a machine-readable code and the recorded order id."""

    status_code = http.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "Order refused."
    default_code = "order_refused"


def find_by_request_id(investor, data):
    """The order already created for this request_id, if any."""
    request_id = data.get("request_id")
    if not request_id:
        return None
    return Order.objects.filter(
        trading_account__investor=investor,
        trading_account_id=data.get("trading_account"),
        request_id=request_id,
    ).first()


def last_close(security):
    row = (
        MarketData.objects.filter(security=security)
        .order_by("-trading_date")
        .values_list("close_price", flat=True)
        .first()
    )
    return row


def check_trade_rules(*, investor, security, quantity, price):
    """Rules that are recorded as a rejected order when broken."""
    if quantity != quantity.to_integral_value():
        raise RuleViolation("fractional_quantity", "Quantity must be a whole number.", "quantity")
    if quantity > limits.MAX_QUANTITY:
        raise RuleViolation(
            "quantity_too_large",
            f"Quantity may not exceed {limits.MAX_QUANTITY:f} units.", "quantity",
        )
    value = quantity * price
    if value > limits.MAX_ORDER_VALUE:
        raise RuleViolation(
            "value_too_large",
            f"Order value may not exceed {limits.MAX_ORDER_VALUE:f}.", "price",
        )
    close = last_close(security)
    if close:
        low, high = close * (1 - limits.PRICE_BAND), close * (1 + limits.PRICE_BAND)
        if not (low <= price <= high):
            raise RuleViolation(
                "price_out_of_band",
                f"Price must be within {int(limits.PRICE_BAND * 100)}% of the last close "
                f"({low:.2f} to {high:.2f}).", "price",
            )
    open_count = Order.objects.filter(
        trading_account__investor=investor, status__in=OPEN_STATUSES
    ).count()
    if open_count >= limits.MAX_OPEN_ORDERS:
        raise RuleViolation(
            "too_many_open_orders",
            f"You may have at most {limits.MAX_OPEN_ORDERS} open orders.",
        )


def resolve_refs(investor, data):
    """Turn account_number / symbol into ids. Returns a cleaned copy of data."""
    data = dict(data)
    account_number = data.pop("account_number", None)
    symbol = data.pop("symbol", None)
    if data.get("trading_account") is None and account_number is not None:
        acc = TradingAccount.objects.filter(
            account_number=account_number, investor=investor
        ).first()
        data["trading_account"] = acc.pk if acc else 0
    if data.get("security") is None and symbol is not None:
        sec = Security.objects.filter(symbol__iexact=symbol).first()
        data["security"] = sec.pk if sec else 0
    return data


def validate_order(*, investor, trading_account, security, order_type, quantity, price, **_):
    """Business validation (BR-I19 to I25). Returns (account, security)."""
    account = (
        TradingAccount.objects.select_related("broker")
        .filter(pk=trading_account, investor=investor)
        .first()
    )
    if account is None:
        raise ValidationError({"trading_account": "Trading account not found."})
    if not account.is_active:
        raise ValidationError({"trading_account": "This trading account is not active."})
    if not account.broker.is_active:
        raise ValidationError(
            {"trading_account": "The broker for this account is not active."}
        )

    sec = (
        Security.objects.select_related("company")
        .filter(pk=security, is_active=True, company__is_active=True)
        .first()
    )
    if sec is None:
        raise ValidationError({"security": "Security not found or not available."})
    if not BrokerSecurityAssignment.objects.filter(
        broker=account.broker, security=sec, is_active=True
    ).exists():
        raise ValidationError(
            {"security": "Your broker is not authorised to trade this security."}
        )

    if order_type == Order.OrderType.SELL:
        holding = Holding.objects.filter(investor=investor, security=sec).first()
        held = holding.quantity if holding else Decimal("0")
        available = held - _reserved_sell_quantity(investor, sec)
        if quantity > available:
            raise RuleViolation(
                "insufficient_holding",
                f"Insufficient holding. Available to sell: {available:f}", "quantity",
            )

    check_trade_rules(investor=investor, security=sec, quantity=quantity, price=price)
    return account, sec


@transaction.atomic
def _place_order(
    *, investor, trading_account, security, order_type, quantity, price,
    request_id=None, **_
):
    if request_id:
        existing = Order.objects.filter(
            trading_account__investor=investor,
            trading_account_id=trading_account,
            request_id=request_id,
        ).first()
        if existing:
            return existing, False

    # Rate limit (a gate: not recorded as an order).
    recent = Order.objects.filter(
        trading_account__investor=investor,
        created_at__gte=timezone.now() - timedelta(minutes=1),
    ).count()
    if recent >= limits.MAX_ORDERS_PER_MINUTE:
        raise Throttled(detail="Too many orders. Please wait a minute and try again.")

    # Lock the holding row so two simultaneous sells cannot over-commit it.
    list(Holding.objects.select_for_update().filter(investor=investor, security_id=security))

    account, sec = validate_order(
        investor=investor,
        trading_account=trading_account,
        security=security,
        order_type=order_type,
        quantity=quantity,
        price=price,
    )
    order = Order.objects.create(
        trading_account=account,
        security=sec,
        order_type=order_type,
        quantity=quantity,
        price=price,
        status=Order.Status.PENDING,
        request_id=request_id or None,
    )
    Notification.objects.create(
        investor=investor,
        title="Order received",
        message=f"Your {order_type} order for {quantity:f} {sec.symbol} at {price} was received.",
        notification_type=Notification.NotificationType.ORDER,
    )
    return order, True


def place_order(*, investor, trading_account, security, order_type, quantity, price,
                request_id=None, **extra):
    """Returns (order, created). A repeated request_id returns the first order.

    A broken business rule is recorded as a REJECTED order (with the reason)
    and reported to the caller as HTTP 422 with a code.
    """
    kwargs = dict(
        investor=investor, trading_account=trading_account, security=security,
        order_type=order_type, quantity=quantity, price=price, request_id=request_id,
    )
    try:
        return _place_order(**kwargs)
    except RuleViolation as violation:
        order = _record_rejected(**kwargs, reason=violation.message)
        raise OrderRefused(
            {"code": violation.code, "detail": violation.message, "order_id": order.pk}
        )


def _record_rejected(*, investor, trading_account, security, order_type, quantity,
                     price, request_id, reason):
    with transaction.atomic():
        account = TradingAccount.objects.get(pk=trading_account, investor=investor)
        order = Order.objects.create(
            trading_account=account, security_id=security, order_type=order_type,
            # A fractional quantity is stored as given (field allows 4 places).
            quantity=quantity, price=price, status=Order.Status.REJECTED,
            request_id=request_id or None, rejection_reason=reason[:255],
        )
        Notification.objects.create(
            investor=investor, title="Order rejected",
            message=f"Your order #{order.pk} was rejected: {reason}",
            notification_type=Notification.NotificationType.ORDER,
        )
    return order


@transaction.atomic
def cancel_order(*, investor, order_id):
    order = (
        Order.objects.select_for_update()
        .filter(pk=order_id, trading_account__investor=investor)
        .first()
    )
    if order is None:
        raise NotFound("Order not found.")
    if order.status not in CANCELLABLE_STATUSES:
        raise ValidationError(
            {"status": f"An order with status {order.status} cannot be cancelled."}
        )

    order.status = Order.Status.CANCELLED
    order.save(update_fields=["status", "updated_at"])
    Notification.objects.create(
        investor=investor,
        title="Order cancelled",
        message=f"Your order #{order.pk} was cancelled.",
        notification_type=Notification.NotificationType.ORDER,
    )
    return order
