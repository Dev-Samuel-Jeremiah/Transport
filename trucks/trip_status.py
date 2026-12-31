"""The status a truck shows: the status of its latest trip, as the Transits
page shows it. Used by the Trucks pages and the company dashboard, so a
status update on the Transits page shows everywhere straight away."""

from django.db.models import OuterRef, Subquery

from transit.models import Transit

TRIP_STATUS_LABELS = dict(Transit.Status.choices)


def with_trip_status(trucks):
    """Annotate each truck with `trip_status`: the status of its latest trip
    (None if it has never run one)."""
    latest_trip = Transit.objects.filter(truck=OuterRef('pk')).order_by('-created_at', '-pk')
    return trucks.annotate(trip_status=Subquery(latest_trip.values('status')[:1]))


def label_trip_status(trucks):
    """Give each truck its `trip_status_label`. Returns the trucks as a list."""
    trucks = list(trucks)
    for truck in trucks:
        truck.trip_status_label = TRIP_STATUS_LABELS.get(truck.trip_status, '')
    return trucks
