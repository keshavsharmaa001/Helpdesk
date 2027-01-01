from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import StatusHistory, Ticket

# Current status -> the statuses it may move to.
ALLOWED = {
    "OPEN": {"IN_PROGRESS"},
    "IN_PROGRESS": {"RESOLVED"},
    "RESOLVED": {"CLOSED", "IN_PROGRESS"},
    "CLOSED": set(),
}


# atomic: the history row and the new status are saved together, or not at all.
@transaction.atomic
def change_status(ticket_id, new_status, user):
    # Lock the row, so two requests at once can't both move the same ticket.
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
    if new_status not in ALLOWED[ticket.status]:
        raise ValidationError({"status": "This status change is not allowed."})

    is_admin = user.role == "ADMIN"
    if ticket.status == "RESOLVED":
        # Closing or reopening is up to the person who raised the ticket.
        may_change = is_admin or ticket.created_by_id == user.id
    else:
        may_change = is_admin or ticket.assigned_to_id == user.id
    if not may_change:
        raise PermissionDenied()

    StatusHistory.objects.create(
        ticket=ticket, old_status=ticket.status, new_status=new_status, changed_by=user
    )
    ticket.status = new_status
    ticket.save(update_fields=["status", "updated_at"])
    return ticket
