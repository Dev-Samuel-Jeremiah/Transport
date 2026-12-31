"""Keep every truck on a trip: the Transits register fills itself.

Every truck has a trip, In Transit by default. A trip is created straight
from the truck's saved record (driver, origin, destination, load) for any
truck without an open (Pending or In Transit) trip, whether or not a route
is on file yet. A status update on the Transits page holds: a truck whose
last trip was Delivered or Cancelled is left alone until it is loaded again
(a new waybill, or a different route).

Runs for one company on its own pages, and for every company on the admin
pages, so each truck shows on the admin Transits page without its company
having to open theirs first.
"""

from django.db.models import Max

from trucks.models import Truck
from waybills.models import Waybill

from .forms import generate_reference_code
from .models import TrackingUpdate, Transit
from .services import build_truck_weight_map

AUTO_CREATED_REMARK = "Auto-created from the truck's saved record."
FINISHED_STATUSES = (Transit.Status.DELIVERED, Transit.Status.CANCELLED)
OPEN_STATUSES = (Transit.Status.PENDING, Transit.Status.IN_TRANSIT)


def _norm(text):
    return ' '.join((text or '').split()).casefold()


def same_route(transit, truck):
    return (_norm(transit.origin) == _norm(truck.origin)
            and _norm(transit.destination) == _norm(truck.destination))


def _scoped(qs, company):
    return qs if company is None else qs.filter(company=company)


def sync_trips(user, company=None):
    """Bring the register up to date for one company, or for every company
    when `company` is None."""
    _remove_copies_of_finished_trips(company)
    _fill_blank_routes(company)
    _create_missing_trips(user, company)


def _last_finished_and_waybill(trucks):
    """For each truck: its latest Delivered/Cancelled trip, and when its
    latest waybill was recorded."""
    ids = [t.pk for t in trucks]
    if not ids:
        return {}, {}
    finished = {}
    for transit in (
        Transit.objects.filter(truck_id__in=ids, status__in=FINISHED_STATUSES)
        .order_by('-created_at', '-pk')
        .only('truck_id', 'origin', 'destination', 'created_at')
    ):
        finished.setdefault(transit.truck_id, transit)
    waybill_at = dict(
        Waybill.objects.filter(truck_id__in=ids)
        .order_by()
        .values('truck_id')
        .annotate(at=Max('created_at'))
        .values_list('truck_id', 'at')
    )
    return finished, waybill_at


def _already_ran_current_load(truck, last_finished, last_waybill_at):
    """True when the truck's last finished trip was this same load: same
    route (or no route saved on the truck at all), and no waybill recorded
    for the truck since that trip began. A newer waybill, or a different
    route saved on the truck, means it was loaded again."""
    if last_finished is None:
        return False
    has_route = bool(truck.origin.strip() or truck.destination.strip())
    if has_route and not same_route(last_finished, truck):
        return False
    return last_waybill_at is None or last_waybill_at <= last_finished.created_at


def _create_missing_trips(user, company):
    """Start an In Transit trip for every truck without an open one, unless
    its last finished trip already ran the load it is carrying now."""
    trucks_with_open_trip = _scoped(
        Transit.objects.filter(status__in=OPEN_STATUSES), company
    ).values_list('truck_id', flat=True)

    candidates = list(
        _scoped(Truck.objects.all(), company)
        .exclude(pk__in=trucks_with_open_trip)
        .select_related('assigned_driver')
    )
    finished, waybill_at = _last_finished_and_waybill(candidates)
    candidates = [
        truck for truck in candidates
        if not _already_ran_current_load(truck, finished.get(truck.pk), waybill_at.get(truck.pk))
    ]
    if not candidates:
        return

    # MT comes off the waybill covering each truck's load — capacity_tons
    # is a vehicle spec and is blank on most fleets.
    weight_map = build_truck_weight_map(candidates)

    for truck in candidates:
        transit = Transit.objects.create(
            company_id=truck.company_id,
            truck=truck,
            driver=truck.assigned_driver,
            reference_code=generate_reference_code(),
            origin=truck.origin,
            destination=truck.destination,
            cargo_weight_tons=weight_map.get(truck.pk) or truck.capacity_tons,
            status=Transit.Status.IN_TRANSIT,
            created_by=user,
        )
        # A trip starts In Transit, so its truck is on the road.
        if truck.status != Truck.Status.ON_TRIP:
            truck.status = Truck.Status.ON_TRIP
            truck.save(update_fields=['status'])
        transit.tracking_updates.create(
            status=transit.status,
            location_text=truck.last_known_location or transit.origin,
            source='MANUAL',
            remarks=AUTO_CREATED_REMARK,
            recorded_by=user,
        )


def _fill_blank_routes(company):
    """An open trip started before its truck had a route picks the route up
    once the truck has one. Only blank fields are filled."""
    for transit in (
        _scoped(Transit.objects.filter(status__in=OPEN_STATUSES, is_archived=False), company)
        .filter(truck__isnull=False)
        .exclude(origin__gt='', destination__gt='')
        .select_related('truck')
    ):
        changed = []
        if not transit.origin and transit.truck.origin:
            transit.origin = transit.truck.origin
            changed.append('origin')
        if not transit.destination and transit.truck.destination:
            transit.destination = transit.truck.destination
            changed.append('destination')
        if changed:
            transit.save(update_fields=changed + ['updated_at'])


def _remove_copies_of_finished_trips(company):
    """Delete Pending trips an old sync created as copies of a trip that had
    just been delivered or cancelled.

    Only an untouched auto-created trip goes: still Pending, never departed,
    with no tracking update but the automatic first one, on the same route
    as the truck's previous finished trip, and with no waybill recorded for
    the truck since that trip began.
    """
    pending = list(
        _scoped(
            Transit.objects.filter(
                status=Transit.Status.PENDING,
                is_archived=False,
                actual_departure__isnull=True,
            ),
            company,
        ).select_related('truck')
    )
    if not pending:
        return

    truck_ids = {t.truck_id for t in pending}
    updates = {}
    for transit_id, remarks in (
        TrackingUpdate.objects
        .filter(transit__in=pending)
        .values_list('transit_id', 'remarks')
    ):
        updates.setdefault(transit_id, []).append(remarks)

    finished = {}
    for transit in (
        Transit.objects.filter(truck_id__in=truck_ids, status__in=FINISHED_STATUSES)
        .order_by('-created_at', '-pk')
        .only('truck_id', 'origin', 'destination', 'created_at')
    ):
        finished.setdefault(transit.truck_id, []).append(transit)

    waybill_times = {}
    for truck_id, created_at in (
        Waybill.objects.filter(truck_id__in=truck_ids).values_list('truck_id', 'created_at')
    ):
        waybill_times.setdefault(truck_id, []).append(created_at)

    copies = []
    for transit in pending:
        if updates.get(transit.pk) != [AUTO_CREATED_REMARK]:
            continue
        earlier = next(
            (f for f in finished.get(transit.truck_id, []) if f.created_at < transit.created_at),
            None,
        )
        if earlier is None or not same_route(earlier, transit):
            continue
        if any(at > earlier.created_at for at in waybill_times.get(transit.truck_id, [])):
            continue
        copies.append(transit.pk)

    if copies:
        Transit.objects.filter(pk__in=copies).delete()
