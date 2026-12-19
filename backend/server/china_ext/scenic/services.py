"""Nearby scenic-spot suggestions using metric PostGIS geography operations."""

import math

from django.db.models import BooleanField, FloatField
from django.db.models.expressions import RawSQL

from china_ext.regions.services import make_wgs84_point
from .models import ScenicSpot


def suggest_scenic_by_point(lon, lat, radius_m=2000):
    """Return 5A/4A candidates within ``radius_m``, nearest first.

    Both geometry columns are cast to geography before ``ST_DWithin`` and
    ``ST_Distance`` so the radius and returned distance are metres, not degrees.
    """
    make_wgs84_point(lon, lat)
    radius_m = float(radius_m)
    if not math.isfinite(radius_m) or radius_m <= 0:
        raise ValueError('搜索半径必须是正数。')
    lon = float(lon)
    lat = float(lat)
    point_sql = "ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography"
    return ScenicSpot.objects.annotate(
        within_radius=RawSQL(
            f'ST_DWithin(location::geography, {point_sql}, %s)',
            (lon, lat, radius_m),
            output_field=BooleanField(),
        ),
        distance_m=RawSQL(
            f'ST_Distance(location::geography, {point_sql})',
            (lon, lat),
            output_field=FloatField(),
        ),
    ).filter(within_radius=True).order_by('distance_m', 'code')
