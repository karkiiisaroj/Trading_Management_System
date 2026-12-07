from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework.exceptions import NotFound, ValidationError

from market.models import Security
from notifications.models import Notification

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


def validate_order(*, investor, trading_account, security, order_type, quantity, price):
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

    if order_type == Order.OrderType.SELL:
        holding = Holding.objects.filter(investor=investor, security=sec).first()
        held = holding.quantity if holding else Decimal("0")
        available = held - _reserved_sell_quantity(investor, sec)
        if quantity > available:
            raise ValidationError(
                {"quantity": f"Insufficient holding. Available to sell: {available:f}"}
            )

    return account, sec


@transaction.atomic
def place_order(*, investor, trading_account, security, order_type, quantity, price):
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
    )
    Notification.objects.create(
        investor=investor,
        title="Order received",
        message=f"Your {order_type} order for {quantity:f} {sec.symbol} at {price} was received.",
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
