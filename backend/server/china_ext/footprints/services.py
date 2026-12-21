"""Deduplicated footprint summaries and privacy-conscious annual reports."""

from django.db.models import Count, Min

from china_ext.regions.models import ChinaRegion
from china_ext.scenic.models import ScenicSpot
from china_ext.transport_catalog.services import transport_entries
from .models import FootprintCheckIn

REGION_LEVEL_FIELDS = {
    ChinaRegion.Level.PROVINCE: 'provinces',
    ChinaRegion.Level.CITY: 'cities',
    ChinaRegion.Level.DISTRICT: 'districts',
}


def _user_checkins(user):
    return FootprintCheckIn.objects.filter(user=user)


def release_location_footprints(location):
    """Drop footprint rows that would collide when ``location`` is SET_NULL.

    A footprint row is identified by (user, kind, target_code, visited_date,
    location) and the unique constraint treats NULL locations as equal.  When
    a location is deleted every linked row becomes ``location_id=NULL``; if an
    identical detached row already exists (or several linked rows share the
    key) PostgreSQL rejects the bulk update and deletion fails with 409.

    The detached row is kept; only duplicate rows about to become NULL are
    removed before Django runs its deletion update.  ``pre_delete`` triggers
    this for every delete path, so the operation is safe to repeat.
    """
    linked = list(
        FootprintCheckIn.objects.filter(location_id=location.pk)
        .order_by('id')
        .values_list('id', 'user_id', 'kind', 'target_code', 'visited_date')
    )
    if not linked:
        return 0
    seen = set(
        FootprintCheckIn.objects.filter(location__isnull=True).values_list(
            'user_id', 'kind', 'target_code', 'visited_date'
        )
    )
    duplicate_ids = []
    for row_id, user_id, kind, target_code, visited_date in linked:
        key = (user_id, kind, target_code, visited_date)
        if key in seen:
            duplicate_ids.append(row_id)
        else:
            seen.add(key)
    if duplicate_ids:
        FootprintCheckIn.objects.filter(pk__in=duplicate_ids).delete()
    return len(duplicate_ids)


def _target_codes(checkins, kind):
    return set(
        checkins.filter(kind=kind).values_list('target_code', flat=True).distinct()
    )


def _region_groups(codes):
    groups = {label: [] for label in REGION_LEVEL_FIELDS.values()}
    regions = ChinaRegion.objects.filter(adcode__in=codes).order_by('adcode')
    for region in regions:
        groups[REGION_LEVEL_FIELDS[region.level]].append(region)
    return groups


def _scenic_counts(codes):
    counts = {ScenicSpot.Level.AAAAA: 0, ScenicSpot.Level.AAAA: 0}
    for level in ScenicSpot.objects.filter(code__in=codes).values_list('level', flat=True):
        if level in counts:
            counts[level] += 1
    return counts


def build_footprint_summary(user):
    """Build live counts; repeated visits never inflate the lit-target totals."""
    checkins = _user_checkins(user)
    groups = _region_groups(_target_codes(checkins, FootprintCheckIn.Kind.REGION))
    scenic_counts = _scenic_counts(_target_codes(checkins, FootprintCheckIn.Kind.SCENIC))
    rail_codes = _target_codes(checkins, FootprintCheckIn.Kind.RAIL_LINE)
    road_codes = _target_codes(checkins, FootprintCheckIn.Kind.NATIONAL_ROAD)
    valid_rail = {row['code'] for row in transport_entries('rail_line')}
    valid_roads = {row['code'] for row in transport_entries('national_road')}
    return {
        'provinces_count': len(groups['provinces']),
        'provinces_total': 34,
        'cities_count': len(groups['cities']),
        'districts_count': len(groups['districts']),
        'scenic_5a_count': scenic_counts[ScenicSpot.Level.AAAAA],
        'scenic_4a_count': scenic_counts[ScenicSpot.Level.AAAA],
        'rail_lines_count': len(rail_codes & valid_rail),
        'national_roads_count': len(road_codes & valid_roads),
        'province_adcodes': [region.adcode for region in groups['provinces']],
    }


def _new_target_keys(checkins, year):
    first_visits = checkins.values('kind', 'target_code').annotate(
        first_visited_date=Min('visited_date'),
    )
    return {
        (row['kind'], row['target_code'])
        for row in first_visits
        if row['first_visited_date'].year == year
    }


def _region_payload(regions):
    return [{'adcode': region.adcode, 'name': region.name} for region in regions]


def build_annual_report(user, year):
    """Return aggregate annual travel data without coordinates, notes or addresses."""
    checkins = _user_checkins(user)
    year_checkins = checkins.filter(visited_date__year=year)
    new_keys = _new_target_keys(checkins, year)
    new_region_codes = {
        code for kind, code in new_keys if kind == FootprintCheckIn.Kind.REGION
    }
    new_groups = _region_groups(new_region_codes)
    new_scenic_codes = {
        code for kind, code in new_keys if kind == FootprintCheckIn.Kind.SCENIC
    }
    scenic_counts = _scenic_counts(new_scenic_codes)
    new_rail = {
        code for kind, code in new_keys if kind == FootprintCheckIn.Kind.RAIL_LINE
    }
    new_roads = {
        code for kind, code in new_keys if kind == FootprintCheckIn.Kind.NATIONAL_ROAD
    }

    province_codes = set(
        ChinaRegion.objects.filter(level=ChinaRegion.Level.PROVINCE)
        .values_list('adcode', flat=True)
    )
    top_rows = list(
        year_checkins.filter(
            kind=FootprintCheckIn.Kind.REGION,
            target_code__in=province_codes,
        ).values('target_code').annotate(
            visit_days=Count('visited_date', distinct=True),
            visit_count=Count('id'),
        ).order_by('-visit_days', '-visit_count', 'target_code')[:3]
    )
    names = dict(
        ChinaRegion.objects.filter(
            adcode__in={row['target_code'] for row in top_rows},
        ).values_list('adcode', 'name')
    )
    top_provinces = [
        {
            'adcode': row['target_code'],
            'name': names.get(row['target_code'], row['target_code']),
            'visit_days': row['visit_days'],
            'visit_count': row['visit_count'],
        }
        for row in top_rows
    ]

    return {
        'year': year,
        'new_provinces_count': len(new_groups['provinces']),
        'new_cities_count': len(new_groups['cities']),
        'new_districts_count': len(new_groups['districts']),
        'new_scenic_count': len(new_scenic_codes),
        'new_scenic_5a_count': scenic_counts[ScenicSpot.Level.AAAAA],
        'new_scenic_4a_count': scenic_counts[ScenicSpot.Level.AAAA],
        'new_rail_lines_count': len(new_rail),
        'new_national_roads_count': len(new_roads),
        'new_provinces': _region_payload(new_groups['provinces']),
        'new_cities': _region_payload(new_groups['cities']),
        'new_districts': _region_payload(new_groups['districts']),
        'top_provinces': top_provinces,
        'travel_days': year_checkins.dates('visited_date', 'day').count(),
    }
