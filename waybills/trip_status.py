"""The status a waybill shows: the status of its trip on the Transits page.

A waybill has no direct link to a trip, only through the truck. A truck's
waybills are taken in the order they were recorded, and each one covers the
truck's work until its next waybill. Its trip is:

1. the first trip the truck started after the waybill was recorded and before
   its next waybill (a trip the waybill set off), otherwise
2. the trip already running when the waybill was recorded (a trip that began
   from the truck's record before the waybill was imported).

A waybill with no such trip keeps its own imported status, worded the way the
Transits page words it: "Offloaded" there reads "Delivered".
"""

from collections import Counter, defaultdict

from django.utils import timezone

from transit.models import Transit

from .dates import days_since_departure
from .models import Waybill

# The waybill's own status, in the Transits page's words.
OWN_STATUS_AS_TRIP = {
    Waybill.TransitStatus.PENDING: Transit.Status.PENDING,
    Waybill.TransitStatus.IN_TRANSIT: Transit.Status.IN_TRANSIT,
    Waybill.TransitStatus.OFFLOADED: Transit.Status.DELIVERED,
    Waybill.TransitStatus.CANCELLED: Transit.Status.CANCELLED,
}
STATUS_LABELS = dict(Transit.Status.choices)
FINISHED = (Transit.Status.DELIVERED, Transit.Status.CANCELLED)


def trip_status_map(truck_ids):
    """{waybill_id: Transit status} for every waybill of these trucks that
    has a trip."""
    truck_ids = {t for t in truck_ids if t}
    if not truck_ids:
        return {}

    waybills = defaultdict(list)
    for pk, truck_id, created_at in (
        Waybill.objects.filter(truck_id__in=truck_ids)
        .order_by('created_at', 'pk')
        .values_list('pk', 'truck_id', 'created_at')
    ):
        waybills[truck_id].append((pk, created_at))

    trips = defaultdict(list)
    for truck_id, created_at, status, arrival, updated_at in (
        Transit.objects.filter(truck_id__in=truck_ids)
        .order_by('created_at', 'pk')
        .values_list('truck_id', 'created_at', 'status', 'actual_arrival', 'updated_at')
    ):
        finished_at = (arrival or updated_at) if status in FINISHED else None
        trips[truck_id].append((created_at, status, finished_at))

    result = {}
    for truck_id, rows in waybills.items():
        truck_trips = trips.get(truck_id, [])
        for i, (pk, recorded) in enumerate(rows):
            until = rows[i + 1][1] if i + 1 < len(rows) else None
            started = next(
                (s for c, s, _ in truck_trips if c >= recorded and (until is None or c < until)),
                None,
            )
            if started is None:
                running = [s for c, s, f in truck_trips if c < recorded and (f is None or f > recorded)]
                started = running[-1] if running else None
            if started is not None:
                result[pk] = started
    return result


def effective_status(waybill, trip_map):
    return trip_map.get(waybill.pk) or OWN_STATUS_AS_TRIP.get(waybill.status, Transit.Status.PENDING)


def attach_trip_status(waybills):
    """Give each waybill `trip_status` (a Transit status) and
    `trip_status_label`, for the templates. Returns the waybills as a list."""
    waybills = list(waybills)
    trip_map = trip_status_map(w.truck_id for w in waybills)
    for w in waybills:
        w.trip_status = effective_status(w, trip_map)
        w.trip_status_label = STATUS_LABELS[w.trip_status]
    return waybills


def attach_days_in_transit(waybills):
    """Give each waybill (already through attach_trip_status) `days_in_transit`:
    days from its departure date to today while the trip is still open; None
    for a delivered or cancelled waybill, or a date that cannot be read.
    Used by the waybill tables and their Excel/CSV downloads."""
    today = timezone.localdate()
    for w in waybills:
        w.days_in_transit = (
            None if w.trip_status in FINISHED else days_since_departure(w.date, today)
        )
    return waybills


def _shown_statuses(qs):
    """[(waybill_id, shown status)] for every waybill in `qs`."""
    rows = list(qs.values_list('pk', 'truck_id', 'status'))
    trip_map = trip_status_map(t for _, t, _ in rows)
    return [
        (pk, trip_map.get(pk) or OWN_STATUS_AS_TRIP.get(own, Transit.Status.PENDING))
        for pk, _, own in rows
    ]


def filter_by_trip_status(qs, status):
    """Keep the waybills whose shown status is `status`."""
    return qs.filter(pk__in=[pk for pk, shown in _shown_statuses(qs) if shown == status])


def trip_status_counts(qs):
    """{shown status: number of waybills} for `qs`, for charts."""
    return Counter(shown for _, shown in _shown_statuses(qs))
