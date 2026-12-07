from accounts.models import Investor
from market.models import Security
from trading.models import TradingAccount


def assigned_investors(broker):
    """Investors with an active assignment to this broker."""
    return Investor.objects.filter(
        broker_assignments__broker=broker,
        broker_assignments__is_active=True,
    ).select_related("user")


def managed_accounts(broker):
    """Accounts that belong to this broker AND to an assigned investor."""
    return TradingAccount.objects.filter(
        broker=broker, investor__in=assigned_investors(broker)
    ).select_related("investor")


def authorised_securities(broker):
    return Security.objects.filter(
        broker_assignments__broker=broker,
        broker_assignments__is_active=True,
        is_active=True,
        company__is_active=True,
    ).select_related("company")
