"""Live GPS positions from a Traccar server (GateGPS runs on Traccar).

Set in the server's .env file, never in the code:

    GPS_API_URL=https://gategps.com
    GPS_API_TOKEN=<token generated in GateGPS account settings>

A truck is matched to a GPS device by its GPS device ID (the device's
"Identifier"/IMEI in Traccar), or else by the device name containing the
truck's plate ("NURA - NNR-482XA" for NNR 482 XA; spaces and dashes ignored).
A name match fills in the truck's GPS device ID.

Only the GPS fields are written (latitude, longitude, gps_address,
gps_speed_kmh, gps_last_ping_at, and a missing gps_device_id). The manual
Truck Position (last_known_location) is never touched.
"""
import json
import logging
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

SYNC_EVERY_SECONDS = 120
MIN_PLATE_CHARS = 6
TIMEOUT_SECONDS = 8
KNOTS_TO_KMH = Decimal('1.852')
_CACHE_KEY = 'gps:last-sync'


def settings_from_env():
    url = os.environ.get('GPS_API_URL', '').strip().rstrip('/')
    token = os.environ.get('GPS_API_TOKEN', '').strip()
    return url, token


def is_configured():
    url, token = settings_from_env()
    return bool(url and token)


def _get(url, token, path):
    request = urllib.request.Request(
        f'{url}{path}',
        headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json'},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode('utf-8'))


def _plate_key(text):
    """ "dka-992 yf" and "DKA 992 YF" match."""
    return re.sub(r'[^A-Z0-9]', '', (text or '').upper())


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, dt_timezone.utc)
    return parsed


def _decimal(value, places):
    try:
        return round(Decimal(str(value)), places)
    except (ArithmeticError, TypeError, ValueError):
        return None


def _device_named_for(plate, named):
    """The one device whose name contains the plate ("NURA - NNR-482XA" for
    NNR 482 XA). Plates under 6 characters, or found in more than one device
    name, are not matched, to avoid linking the wrong tracker."""
    key = _plate_key(plate)
    if len(key) < MIN_PLATE_CHARS:
        return None
    hits = [device for name, device in named if key in name]
    return hits[0] if len(hits) == 1 else None


def apply_positions(devices, positions, trucks):
    """Copy each device's latest position onto its truck. Returns the number
    of trucks updated. Pure data in, so it can be tested without a server."""
    latest = {}
    for pos in positions:
        device_id = pos.get('deviceId')
        when = _parse_time(pos.get('fixTime') or pos.get('deviceTime') or pos.get('serverTime'))
        if device_id is None:
            continue
        if device_id not in latest or (when and latest[device_id][0] and when > latest[device_id][0]):
            latest[device_id] = (when, pos)

    by_identifier = {}
    for device in devices:
        identifier = str(device.get('uniqueId') or '').strip()
        if identifier:
            by_identifier[identifier] = device
    named = [(_plate_key(d.get('name')), d) for d in devices]

    updated = 0
    for truck in trucks:
        device = by_identifier.get((truck.gps_device_id or '').strip()) \
            or _device_named_for(truck.registration_number, named)
        if device is None or device.get('id') not in latest:
            continue
        when, pos = latest[device['id']]
        lat, lng = _decimal(pos.get('latitude'), 6), _decimal(pos.get('longitude'), 6)
        if lat is None or lng is None:
            continue
        speed = _decimal(pos.get('speed'), 3)
        truck.latitude, truck.longitude = lat, lng
        truck.gps_address = (pos.get('address') or '')[:255]
        truck.gps_speed_kmh = round(speed * KNOTS_TO_KMH, 1) if speed is not None else None
        truck.gps_last_ping_at = when or timezone.now()
        fields = ['latitude', 'longitude', 'gps_address', 'gps_speed_kmh', 'gps_last_ping_at']
        if not (truck.gps_device_id or '').strip() and device.get('uniqueId'):
            truck.gps_device_id = str(device['uniqueId'])[:80]
            fields.append('gps_device_id')
        truck.save(update_fields=fields)
        updated += 1
    return updated


def sync_positions(trucks=None):
    """Fetch devices and latest positions and update the trucks. Returns the
    number updated; 0 when GPS is not set up or the server cannot be reached
    (the page still loads, the error goes to the log)."""
    url, token = settings_from_env()
    if not (url and token):
        return 0
    from .models import Truck
    try:
        devices = _get(url, token, '/api/devices')
        positions = _get(url, token, '/api/positions')
    except (urllib.error.URLError, OSError, ValueError) as exc:
        logger.warning('GPS sync failed: %s', exc)
        return 0
    if trucks is None:
        trucks = Truck.objects.all()
    return apply_positions(devices, positions, trucks)


def sync_if_due():
    """Sync at most once every SYNC_EVERY_SECONDS, so opening pages does not
    hammer the GPS server. Safe to call on every page load."""
    if not is_configured():
        return 0
    if not cache.add(_CACHE_KEY, True, SYNC_EVERY_SECONDS):
        return 0
    return sync_positions()
