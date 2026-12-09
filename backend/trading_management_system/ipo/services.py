from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from notifications.models import Notification

from .models import IPO, IPOApplication


def is_open_for_applications(ipo):
    today = timezone.localdate()
    return (
        ipo.status == IPO.Status.OPEN
        and ipo.opening_date <= today <= ipo.closing_date
    )


@transaction.atomic
def apply_to_ipo(*, investor, ipo_id, requested_units):
    ipo = IPO.objects.select_related("security").filter(pk=ipo_id).first()
    if ipo is None:
        raise ValidationError({"ipo": "IPO not found."})
    if not is_open_for_applications(ipo):
        raise ValidationError({"ipo": "This IPO is not open for applications."})
    if not ipo.minimum_units <= requested_units <= ipo.maximum_units:
        raise ValidationError(
            {"requested_units": f"Must be between {ipo.minimum_units} and {ipo.maximum_units}."}
        )
    if IPOApplication.objects.filter(investor=investor, ipo=ipo).exists():
        raise ValidationError({"ipo": "You have already applied to this IPO."})

    try:
        with transaction.atomic():
            application = IPOApplication.objects.create(
                investor=investor, ipo=ipo, requested_units=requested_units
            )
    except IntegrityError:
        raise ValidationError({"ipo": "You have already applied to this IPO."})

    Notification.objects.create(
        investor=investor,
        title="IPO application received",
        message=f"Your application for {requested_units} units of {ipo.issue_name} was received.",
        notification_type=Notification.NotificationType.IPO,
    )
    return application


class IPOError(Exception):
    """An admin tried something the IPO's current state does not allow."""


@transaction.atomic
def close_ipo(ipo_id):
    """Stop taking applications (OPEN -> CLOSED)."""
    ipo = IPO.objects.select_for_update().get(pk=ipo_id)
    if ipo.status != IPO.Status.OPEN:
        raise IPOError(f"{ipo.issue_name}: only an OPEN IPO can be closed (it is {ipo.status}).")
    ipo.status = IPO.Status.CLOSED
    ipo.save(update_fields=["status"])
    return ipo


@transaction.atomic
def allot_ipo(ipo_id):
    """Allot units first-come-first-served, then mark the IPO COMPLETED.

    Applications are served in the order they were made. Each gets what it
    asked for until the units run out; the next gets what is left (partial),
    and everyone after gets nothing. Allotment does not create holdings.
    Returns (allotted_count, partial_count, not_allotted_count).
    """
    ipo = IPO.objects.select_for_update().get(pk=ipo_id)
    if ipo.status != IPO.Status.CLOSED:
        raise IPOError(
            f"{ipo.issue_name}: close the IPO before allotting (it is {ipo.status})."
        )

    remaining = ipo.total_units
    counts = {"full": 0, "partial": 0, "none": 0}
    now = timezone.now()
    applications = (
        IPOApplication.objects.select_for_update()
        .filter(ipo=ipo, status=IPOApplication.Status.APPLIED)
        .select_related("investor")
        .order_by("applied_at", "id")
    )
    for app in applications:
        given = min(app.requested_units, remaining)
        remaining -= given
        if given == app.requested_units:
            app.status, message = IPOApplication.Status.ALLOTTED, (
                f"You were allotted {given} units of {ipo.issue_name}."
            )
            counts["full"] += 1
        elif given > 0:
            app.status, message = IPOApplication.Status.PARTIALLY_ALLOTTED, (
                f"You were allotted {given} of {app.requested_units} units of {ipo.issue_name}."
            )
            counts["partial"] += 1
        else:
            app.status, message = IPOApplication.Status.NOT_ALLOTTED, (
                f"You were not allotted any units of {ipo.issue_name}."
            )
            counts["none"] += 1
        app.allotted_units = given
        app.processed_at = now
        app.save(update_fields=["status", "allotted_units", "processed_at"])
        Notification.objects.create(
            investor=app.investor,
            title="IPO result",
            message=message,
            notification_type=Notification.NotificationType.IPO,
        )

    ipo.status = IPO.Status.COMPLETED
    ipo.save(update_fields=["status"])
    return counts["full"], counts["partial"], counts["none"]
