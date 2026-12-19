"""Small, independently degradable summaries for the China home screen."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Q
from django.utils import timezone

from adventures.access.audience import member_collections_q
from adventures.models import ChecklistItem, Collection, Lodging, Transportation
from china_ext.budgets.services import build_budget_payload
from china_ext.footprints.services import (
    build_footprint_summary as build_china_footprint_summary,
)
from china_ext.trip_ext.models import LocationExtension

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')


def _today(value=None):
    return value or timezone.now().astimezone(SHANGHAI_TZ).date()


def _accessible_trips(user):
    return Collection.objects.filter(
        member_collections_q(user),
        type=Collection.Type.TRIP,
        is_archived=False,
    ).distinct()


def select_next_trip(user, today=None):
    today = _today(today)
    trips = _accessible_trips(user)
    active = trips.filter(
        start_date__lte=today, end_date__gte=today,
    ).order_by('start_date', 'id').first()
    if active is not None:
        return active
    return trips.filter(start_date__gt=today).order_by('start_date', 'id').first()


def _destination(trip):
    location = trip.locations.select_related('city').order_by('created_at', 'id').first()
    if location is None:
        return None
    if location.city_id and location.city:
        return location.city.name
    return location.location or location.name


def build_next_trip(user, today=None):
    today = _today(today)
    trip = select_next_trip(user, today)
    if trip is None:
        return None
    counts = ChecklistItem.objects.filter(checklist__collection=trip).aggregate(
        checklist_total=Count('id'),
        checklist_done=Count('id', filter=Q(is_checked=True)),
    )
    active = trip.start_date <= today <= trip.end_date
    return {
        'trip_id': str(trip.id),
        'title': trip.name,
        'destination': _destination(trip),
        'start_date': trip.start_date.isoformat(),
        'end_date': trip.end_date.isoformat(),
        'status': 'active' if active else 'upcoming',
        'days_offset': (trip.start_date - today).days,
        'checklist_done': counts['checklist_done'],
        'checklist_total': counts['checklist_total'],
    }


def _as_shanghai(value):
    if value is None:
        return None
    if timezone.is_naive(value):
        return timezone.make_aware(value, SHANGHAI_TZ)
    return timezone.localtime(value, SHANGHAI_TZ)


def _iso(value):
    localized = _as_shanghai(value)
    return localized.isoformat() if localized is not None else None


def _schedule_item(kind, item_id, trip, title, start_at, end_at=None, location=None):
    localized = _as_shanghai(start_at)
    return {
        'type': kind,
        'id': str(item_id),
        'trip_id': str(trip.id),
        'title': title,
        'date': localized.date().isoformat(),
        'start_at': _iso(start_at),
        'end_at': _iso(end_at),
        'location': location,
    }


def build_upcoming_schedule(user, today=None):
    today = _today(today)
    trip = select_next_trip(user, today)
    if trip is None:
        return []
    window_start = datetime.combine(today, time.min, tzinfo=SHANGHAI_TZ)
    window_end = window_start + timedelta(days=2)
    items = []

    transportation = Transportation.objects.filter(
        collection=trip, date__gte=window_start, date__lt=window_end,
    ).order_by('date', 'id')
    for row in transportation:
        places = [value for value in (row.from_location, row.to_location) if value]
        items.append(_schedule_item(
            'transport', row.id, trip, row.name, row.date, row.end_date,
            ' → '.join(places) or None,
        ))

    lodging = Lodging.objects.filter(
        collection=trip, check_in__gte=window_start, check_in__lt=window_end,
    ).order_by('check_in', 'id')
    for row in lodging:
        items.append(_schedule_item(
            'lodging', row.id, trip, row.name, row.check_in, row.check_out, row.location,
        ))

    reservations = LocationExtension.objects.filter(
        location__collections=trip,
        reservation_time__gte=window_start,
        reservation_time__lt=window_end,
    ).select_related('location').distinct().order_by('reservation_time', 'location_id')
    for row in reservations:
        items.append(_schedule_item(
            'attraction', row.location_id, trip, row.location.name, row.reservation_time,
            location=row.location.location or row.location.name,
        ))

    items.sort(key=lambda row: (row['start_at'] or '', row['title']))
    return items[:6]


def build_budget_summary(user, today=None):
    trip = select_next_trip(user, _today(today))
    if trip is None:
        return None
    payload = build_budget_payload(trip)
    return {
        'trip_id': payload['trip_id'],
        'currency': payload['currency'],
        'total_budget_cents': payload['total_budget_cents'],
        'total_spent_cents': payload['total_spent_cents'],
        'remaining_cents': payload['remaining_cents'],
        'is_over_budget': payload['is_over_budget'],
    }


def build_footprint_summary(user):
    """Connect F6 to F3 while preserving the existing home-screen contract."""
    summary = build_china_footprint_summary(user)
    return {
        'visited_provinces': summary['provinces_count'],
        'visited_cities': summary['cities_count'],
        'visited_locations': (
            summary['districts_count']
            + summary['scenic_5a_count']
            + summary['scenic_4a_count']
            + summary['rail_lines_count']
            + summary['national_roads_count']
        ),
    }
