from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from market.models import BrokerSecurityAssignment
from notifications.models import Notification

from .models import BrokerActivity
from trading.models import Holding, Order, Trade, Transaction

from .scope import managed_accounts

QTY_FIELD = DecimalField(max_digits=18, decimal_places=4)
TWO_PLACES = Decimal("0.01")
FOUR_PLACES = Decimal("0.0001")


def managed_orders(broker):
    return (
        Order.objects.filter(trading_account__in=managed_accounts(broker))
        .select_related("trading_account__investor", "security")
        .annotate(
            executed_quantity=Coalesce(
                Sum("trades__quantity"), Value(Decimal("0")), output_field=QTY_FIELD
            )
        )
    )


def get_managed_order(broker, order_id, *, lock=False):
    queryset = Order.objects.filter(
        pk=order_id, trading_account__in=managed_accounts(broker)
    )
    if lock:
        queryset = queryset.select_for_update()
    order = queryset.select_related("trading_account__investor", "security").first()
    if order is None:
        raise NotFound("Order not found.")

    # BR-B15 / BR-B22: a broker only acts on securities assigned to them.
    assigned = BrokerSecurityAssignment.objects.filter(
        broker=broker, security=order.security, is_active=True
    ).exists()
    if not assigned:
        raise PermissionDenied("You are not assigned to this security.")
    return order


def _notify(order, title, message, kind=Notification.NotificationType.ORDER):
    Notification.objects.create(
        investor=order.trading_account.investor,
        title=title,
        message=message,
        notification_type=kind,
    )


def _log(broker, order, action, details=""):
    BrokerActivity.objects.create(
        broker=broker, order=order, action=action, details=details[:255]
    )


@transaction.atomic
def submit_order(*, broker, order_id):
    order = get_managed_order(broker, order_id, lock=True)
    if order.status != Order.Status.PENDING:
        raise ValidationError(
            {"status": f"Only PENDING orders can be submitted, not {order.status}."}
        )
    if not order.trading_account.is_active:
        raise ValidationError({"trading_account": "This trading account is not active."})

    order.status = Order.Status.SUBMITTED
    order.save(update_fields=["status", "updated_at"])
    _notify(order, "Order submitted", f"Your order #{order.pk} was submitted to the market.")
    _log(broker, order, BrokerActivity.Action.SUBMITTED,
         f"{order.order_type} {order.quantity:f} {order.security.symbol} @ {order.price}")
    return order


@transaction.atomic
def reject_order(*, broker, order_id, reason=""):
    order = get_managed_order(broker, order_id, lock=True)
    if order.status not in (Order.Status.PENDING, Order.Status.SUBMITTED):
        raise ValidationError(
            {"status": f"An order with status {order.status} cannot be rejected."}
        )

    order.status = Order.Status.REJECTED
    order.rejection_reason = (reason or "")[:255]
    order.save(update_fields=["status", "rejection_reason", "updated_at"])
    detail = f" Reason: {reason}" if reason else ""
    _notify(order, "Order rejected", f"Your order #{order.pk} was rejected.{detail}")
    _log(broker, order, BrokerActivity.Action.REJECTED,
         f"{order.security.symbol}: {reason}" if reason else order.security.symbol)
    return order


@transaction.atomic
def execute_order(*, broker, order_id, quantity=None, execution_price=None):
    """Fill (part of) a submitted order.

    Creates a Trade and its Transaction, updates the order status, updates the
    investor's holding and notifies the investor.
    """
    order = get_managed_order(broker, order_id, lock=True)

    if order.status not in (Order.Status.SUBMITTED, Order.Status.PARTIALLY_EXECUTED):
        raise ValidationError(
            {"status": f"Only SUBMITTED or PARTIALLY_EXECUTED orders can be executed, not {order.status}."}
        )
    if not order.trading_account.is_active:
        raise ValidationError({"trading_account": "This trading account is not active."})

    already_done = Trade.objects.filter(order=order).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    remaining = order.quantity - already_done

    quantity = remaining if quantity is None else quantity
    execution_price = order.price if execution_price is None else execution_price

    if quantity <= 0 or quantity > remaining:
        raise ValidationError({"quantity": f"Must be above 0 and at most the remaining {remaining:f}."})

    # Limit-price rule: a buy may not fill above its limit, a sell not below it.
    if order.order_type == Order.OrderType.BUY and execution_price > order.price:
        raise ValidationError({"execution_price": f"A BUY cannot execute above its limit price {order.price}."})
    if order.order_type == Order.OrderType.SELL and execution_price < order.price:
        raise ValidationError({"execution_price": f"A SELL cannot execute below its limit price {order.price}."})

    investor = order.trading_account.investor
    holding = (
        Holding.objects.select_for_update()
        .filter(investor=investor, security=order.security)
        .first()
    )

    if order.order_type == Order.OrderType.BUY:
        if holding is None:
            holding = Holding(investor=investor, security=order.security, quantity=Decimal("0"), average_cost=Decimal("0"))
        new_quantity = holding.quantity + quantity
        total_cost = holding.quantity * holding.average_cost + quantity * execution_price
        holding.average_cost = (total_cost / new_quantity).quantize(FOUR_PLACES)
        holding.quantity = new_quantity
    else:
        if holding is None or holding.quantity < quantity:
            raise ValidationError({"quantity": "The investor does not hold enough of this security."})
        holding.quantity = holding.quantity - quantity
        if holding.quantity == 0:
            holding.average_cost = Decimal("0")
    holding.save()

    trade = Trade.objects.create(
        order=order,
        quantity=quantity,
        execution_price=execution_price,
        status=Trade.Status.SETTLED,
    )
    Transaction.objects.create(
        trade=trade,
        transaction_type=order.order_type,
        amount=(quantity * execution_price).quantize(TWO_PLACES),
        status=Transaction.Status.COMPLETED,
    )

    if already_done + quantity == order.quantity:
        order.status = Order.Status.EXECUTED
    else:
        order.status = Order.Status.PARTIALLY_EXECUTED
    order.save(update_fields=["status", "updated_at"])

    _notify(
        order,
        "Trade executed",
        f"Your {order.order_type} order #{order.pk}: {quantity:f} {order.security.symbol} at {execution_price}.",
        kind=Notification.NotificationType.TRADE,
    )
    _log(broker, order, BrokerActivity.Action.EXECUTED,
         f"{quantity:f} {order.security.symbol} @ {execution_price}")
    return trade
