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
