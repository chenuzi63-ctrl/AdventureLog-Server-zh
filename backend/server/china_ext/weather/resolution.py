"""City-name to adcode resolution with a 7-day shared cache.

Local administrative data (``ChinaRegion``) is always checked first so that
repeated weather queries for the same city name never call AMap's geocoding
endpoints.  A successful weather response also teaches the mapping, which is
kept for seven days.
"""

import hashlib

from django.core.cache import cache

RESOLUTION_CACHE_SECONDS = 7 * 24 * 60 * 60


def _cache_key(city):
    digest = hashlib.sha256(city.strip().lower().encode('utf-8')).hexdigest()
    return f'china:resolution:city:{digest}'


def _normalized_names(city):
    text = city.strip()
    if not text:
        return []
    names = [text]
    if text.endswith('市'):
        names.append(text[:-1])
    else:
        names.append(f'{text}市')
    return names


def _valid_adcode(value):
    return isinstance(value, str) and len(value) == 6 and value.isdigit()


def resolve_city_adcode(city):
    """Return a 6-digit adcode for a city name, or ``None`` when unknown."""
    if not city or not city.strip():
        return None
    key = _cache_key(city)
    cached = cache.get(key)
    if _valid_adcode(cached):
        return cached

    from china_ext.regions.models import ChinaRegion

    names = _normalized_names(city)
    region = None
    try:
        region = (
            ChinaRegion.objects.filter(level=ChinaRegion.Level.CITY, name__in=names)
            .order_by('adcode')
            .first()
        )
        if region is None:
            region = (
                ChinaRegion.objects.filter(level=ChinaRegion.Level.DISTRICT, name__in=names)
                .order_by('adcode')
                .first()
            )
    except Exception:
        region = None
    if region is None:
        return None
    adcode = region.adcode
    cache.set(key, adcode, RESOLUTION_CACHE_SECONDS)
    return adcode


def remember_city_adcode(city, adcode):
    """Store an adcode learned from a successful upstream weather response."""
    if not city or not city.strip() or not _valid_adcode(adcode):
        return
    cache.set(_cache_key(city), adcode, RESOLUTION_CACHE_SECONDS)
