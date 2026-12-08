"""Trading PIN: set, verify (with lockout) and single-use order approvals."""
import hashlib
import re
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone
from rest_framework import status as http
from rest_framework.exceptions import APIException, ValidationError

from trading import limits

from .models import Investor, PinApproval

PIN_PATTERN = re.compile(r"^\d{4,6}$")


class PinError(APIException):
    status_code = http.HTTP_400_BAD_REQUEST
    default_code = "pin_error"

    def __init__(self, code, detail, status_code=None, **extra):
        if status_code:
            self.status_code = status_code
        super().__init__({"code": code, "detail": detail, **extra})


def fingerprint(*, trading_account, security, order_type, quantity, price):
    """What an approval is bound to, so it cannot be reused for another order."""
    return "|".join(
        [str(trading_account), str(security), order_type,
         f"{quantity.normalize():f}", f"{price:.2f}"]
    )


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def set_pin(*, investor, user, password, new_pin):
    if not user.check_password(password):
        raise PinError("wrong_password", "The account password is incorrect.")
    if not PIN_PATTERN.match(new_pin or ""):
        raise ValidationError({"new_pin": "The PIN must be 4 to 6 digits."})
    investor.pin_hash = make_password(new_pin)
    investor.pin_failed_attempts = 0
    investor.pin_locked_until = None
    investor.save(update_fields=["pin_hash", "pin_failed_attempts", "pin_locked_until"])


@transaction.atomic
def authorize(*, investor, pin, order_fingerprint):
    """Check the PIN. Returns (token, expires_at) bound to the order."""
    investor = Investor.objects.select_for_update().get(pk=investor.pk)
    now = timezone.now()

    if not investor.pin_set:
        raise PinError("pin_not_set", "Set a trading PIN before placing orders.")
    if investor.pin_locked_until and investor.pin_locked_until > now:
        raise PinError(
            "pin_locked", "Too many wrong PIN attempts. Try again later.",
            status_code=423, locked_until=investor.pin_locked_until.isoformat(),
        )

    if not check_password(pin or "", investor.pin_hash):
        investor.pin_failed_attempts += 1
        if investor.pin_failed_attempts >= limits.PIN_MAX_ATTEMPTS:
            investor.pin_failed_attempts = 0
            investor.pin_locked_until = now + limits.PIN_LOCKOUT
            investor.save(update_fields=["pin_failed_attempts", "pin_locked_until"])
            # Return (not raise) so the counter commits; the caller raises.
            locked = True
        else:
            investor.save(update_fields=["pin_failed_attempts"])
            locked = False
        remaining = max(limits.PIN_MAX_ATTEMPTS - investor.pin_failed_attempts, 0)
        return _failure(locked, remaining, investor)

    investor.pin_failed_attempts = 0
    investor.pin_locked_until = None
    investor.save(update_fields=["pin_failed_attempts", "pin_locked_until"])

    token = secrets.token_urlsafe(32)
    expires_at = now + limits.AUTHORIZATION_TTL
    PinApproval.objects.create(
        investor=investor, token_hash=_hash_token(token),
        fingerprint=order_fingerprint, expires_at=expires_at,
    )
    return token, expires_at


class _Failure:
    """Sentinel so authorize() can commit the counter before raising."""

    def __init__(self, exc):
        self.exc = exc


def _failure(locked, remaining, investor):
    if locked:
        exc = PinError(
            "pin_locked", "Too many wrong PIN attempts. Try again later.",
            status_code=423, locked_until=investor.pin_locked_until.isoformat(),
        )
    else:
        exc = PinError("wrong_pin", "Incorrect PIN.", attempts_remaining=remaining)
    return _Failure(exc)


def authorize_or_raise(*, investor, pin, order_fingerprint):
    result = authorize(investor=investor, pin=pin, order_fingerprint=order_fingerprint)
    if isinstance(result, _Failure):
        raise result.exc
    return result


@transaction.atomic
def consume(*, investor, token, order_fingerprint):
    """Validate and use up an approval token. Raises PinError if it is not valid."""
    if not getattr(settings, "TRADING_PIN_REQUIRED", True):
        return
    if not token:
        raise PinError(
            "authorization_required", "A PIN authorization is required for this order.",
            status_code=http.HTTP_403_FORBIDDEN,
        )
    approval = (
        PinApproval.objects.select_for_update()
        .filter(investor=investor, token_hash=_hash_token(token))
        .first()
    )
    if approval is None:
        raise PinError("authorization_invalid", "The authorization is not valid.",
                       status_code=http.HTTP_403_FORBIDDEN)
    if approval.used_at is not None:
        raise PinError("authorization_used", "This authorization was already used.",
                       status_code=http.HTTP_403_FORBIDDEN)
    if approval.expires_at <= timezone.now():
        raise PinError("authorization_expired", "The authorization has expired.",
                       status_code=http.HTTP_403_FORBIDDEN)
    if approval.fingerprint != order_fingerprint:
        raise PinError("authorization_mismatch",
                       "The authorization was issued for a different order.",
                       status_code=http.HTTP_403_FORBIDDEN)
    approval.used_at = timezone.now()
    approval.save(update_fields=["used_at"])
