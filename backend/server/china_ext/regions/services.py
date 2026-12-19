"""PostGIS point-to-region matching with a safe centre-point fallback."""

import math

from django.contrib.gis.geos import Point
from django.contrib.gis.db.models.functions import Distance
from django.db.models import Case, IntegerField, Value, When

from .models import ChinaRegion

_LEVEL_DEPTH = {
    ChinaRegion.Level.PROVINCE: 0,
    ChinaRegion.Level.CITY: 1,
    ChinaRegion.Level.DISTRICT: 2,
}


def make_wgs84_point(lon, lat):
    """Build a validated WGS-84 point without applying any CRS transformation."""
    lon = float(lon)
    lat = float(lat)
    if not math.isfinite(lon) or not math.isfinite(lat):
        raise ValueError('坐标必须是有限数值。')
    if not -180 <= lon <= 180 or not -90 <= lat <= 90:
        raise ValueError('经纬度超出有效范围。')
    return Point(lon, lat, srid=4326)


def match_region_by_point(lon, lat, level=None):
    """Return the deepest containing region, or the nearest centre at that level.

    ``ST_Contains`` is used whenever polygons are available.  The optional level
    argument is useful to retrieve every administrative tier independently.
    """
    if level is not None and level not in _LEVEL_DEPTH:
        raise ValueError('未知行政区划级别。')
    point = make_wgs84_point(lon, lat)
    regions = ChinaRegion.objects.all()
    if level is not None:
        regions = regions.filter(level=level)

    depth = Case(
        *(When(level=value, then=Value(order)) for value, order in _LEVEL_DEPTH.items()),
        output_field=IntegerField(),
    )
    matched = regions.filter(geom__isnull=False, geom__contains=point).order_by(
        depth.desc(), 'adcode',
    ).first()
    if matched is not None:
        return matched
    if regions.filter(geom__isnull=False).exists():
        return None

    # A seed catalogue may contain centres only.  Restricting the fallback to the
    # requested level avoids accidentally returning a district as a province.
    fallback = regions.filter(center__isnull=False)
    if level is None:
        fallback = fallback.filter(level=ChinaRegion.Level.PROVINCE)
    return fallback.annotate(
        distance=Distance('center', point, spheroid=True),
    ).order_by('distance', 'adcode').first()


def match_regions_by_point(lon, lat):
    """Return ``{level: ChinaRegion | None}`` for province, city and district."""
    return {
        level: match_region_by_point(lon, lat, level=level)
        for level in _LEVEL_DEPTH
    }
