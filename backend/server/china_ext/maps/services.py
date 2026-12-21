"""Place search and reverse geocoding with WGS-84 as the public contract."""

import hashlib
import json
import time
import uuid

from django.core.cache import cache

from china_ext.utils.coord_transform import gcj02_to_wgs84, wgs84_to_gcj02
from china_ext.utils.http import UpstreamError, amap_api_key, get_upstream_json

AMAP_SEARCH_URL = 'https://restapi.amap.com/v3/place/text'
AMAP_REVERSE_URL = 'https://restapi.amap.com/v3/geocode/regeo'
OSM_SEARCH_URL = 'https://nominatim.openstreetmap.org/search'
OSM_REVERSE_URL = 'https://nominatim.openstreetmap.org/reverse'
SEARCH_FALLBACK_MESSAGE = '高德搜索暂不可用，已自动切换至备用数据源'
REVERSE_FALLBACK_MESSAGE = '高德逆地理暂不可用，已自动切换至备用数据源'
SEARCH_CACHE_SECONDS = 10 * 60
REVERSE_CACHE_SECONDS = 7 * 24 * 60 * 60
REVERSE_CACHE_PRECISION = 4
LOCK_TIMEOUT_SECONDS = 30
LOCK_WAIT_SECONDS = 15
LOCK_POLL_SECONDS = 0.05


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _valid_coordinates(lat, lon):
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180


def _category(*values):
    text = ';'.join(value for value in values if isinstance(value, str)).lower()
    rules = (
        ('service_area', ('服务区', 'service_area', 'services')),
        ('ev_charge', ('充电', '加油站', '加气站', 'charging_station', 'fuel')),
        ('restroom', ('公共厕所', '卫生间', '厕所', 'toilets')),
        ('metro', ('地铁站', '轨道交通', 'subway', 'metro')),
        ('airport', ('机场', 'aeroway', 'airport')),
        ('scenic', ('风景名胜', '旅游景点', '公园广场', 'attraction', 'viewpoint', 'theme_park')),
        ('food', ('餐饮服务', '美食', '餐厅', '饭店', 'restaurant', 'cafe', 'fast_food')),
        ('lodging', ('住宿服务', '宾馆酒店', '酒店', '旅馆', 'hotel', 'guest_house', 'hostel')),
        ('parking', ('停车场', 'parking')),
        ('station', ('火车站', '汽车站', '车站', '港口', '交通设施', 'station', 'bus_stop', 'ferry_terminal')),
    )
    for category, needles in rules:
        if any(needle in text for needle in needles):
            return category
    return 'other'


def _amap_display_name(poi):
    result = ''
    province = _text(poi.get('pname'))
    city = _text(poi.get('cityname'))
    district = _text(poi.get('adname'))
    address = _text(poi.get('address'))
    for part in (province, city, district, address):
        if part and part not in result:
            result += part
    return result or _text(poi.get('name'))


def _amap_search(query, city, page, size):
    params = {
        'key': amap_api_key(),
        'keywords': query,
        'offset': size,
        'page': page,
        'output': 'json',
        'extensions': 'base',
    }
    if city:
        params.update({'city': city, 'citylimit': 'true'})
    payload = get_upstream_json(AMAP_SEARCH_URL, params=params)
    if not isinstance(payload, dict) or payload.get('status') != '1':
        raise UpstreamError('AMap search failed.')

    results = []
    for poi in payload.get('pois') or []:
        if not isinstance(poi, dict):
            continue
        location = _text(poi.get('location'))
        if not location or ',' not in location:
            continue
        lon_text, lat_text = location.split(',', 1)
        gcj_lon, gcj_lat = _number(lon_text), _number(lat_text)
        if not _valid_coordinates(gcj_lat, gcj_lon):
            continue
        lon, lat = gcj02_to_wgs84(gcj_lon, gcj_lat)
        poi_type = _text(poi.get('type')) or ''
        results.append({
            'id': _text(poi.get('id')) or '',
            'name': _text(poi.get('name')) or '',
            'display_name': _amap_display_name(poi),
            'lat': round(lat, 6),
            'lon': round(lon, 6),
            'adcode': _text(poi.get('adcode')),
            'province': _text(poi.get('pname')),
            'city': _text(poi.get('cityname')) or _text(poi.get('pname')),
            'district': _text(poi.get('adname')),
            'category': _category(poi_type),
            'types': poi_type,
            'provider': 'amap',
        })
    return {'provider': 'amap', 'degraded': False, 'message': None, 'results': results}


def _osm_search(query, city, page, size):
    osm_query = f'{query}, {city}' if city else query
    limit = min(page * size, 50)
    payload = get_upstream_json(OSM_SEARCH_URL, params={
        'q': osm_query,
        'format': 'jsonv2',
        'addressdetails': 1,
        'accept-language': 'zh-CN',
        'dedupe': 1,
        'limit': limit,
    })
    if not isinstance(payload, list):
        raise UpstreamError('OSM search failed.')

    offset = (page - 1) * size
    results = []
    for item in payload[offset:offset + size]:
        if not isinstance(item, dict):
            continue
        lat, lon = _number(item.get('lat')), _number(item.get('lon'))
        if not _valid_coordinates(lat, lon):
            continue
        address = item.get('address') if isinstance(item.get('address'), dict) else {}
        osm_type = _text(item.get('osm_type')) or 'node'
        osm_id = item.get('osm_id') or item.get('place_id') or ''
        results.append({
            'id': f'{osm_type}/{osm_id}',
            'name': _text(item.get('name')) or _text(item.get('display_name')) or '',
            'display_name': _text(item.get('display_name')),
            'lat': round(lat, 6),
            'lon': round(lon, 6),
            'adcode': None,
            'province': _text(address.get('province')) or _text(address.get('state')),
            'city': (_text(address.get('city')) or _text(address.get('town'))
                     or _text(address.get('municipality')) or _text(address.get('county'))),
            'district': (_text(address.get('city_district')) or _text(address.get('district'))
                         or _text(address.get('county')) or _text(address.get('suburb'))),
            'category': _category(item.get('category'), item.get('type')),
            'types': ';'.join(filter(None, (_text(item.get('category')), _text(item.get('type'))))),
            'provider': 'osm',
        })
    return {
        'provider': 'osm',
        'degraded': True,
        'message': SEARCH_FALLBACK_MESSAGE,
        'results': results,
    }


def _search_cache_key(query, city, page, size):
    """Normalize the search tuple so equivalent requests share one cache entry.

    Surrounding whitespace is dropped and the city is compared case-insensitively;
    the upstream call still receives the caller's own spelling.
    """
    normalized = json.dumps(
        [query.strip(), (city or '').strip().lower(), int(page), int(size)],
        ensure_ascii=False,
        separators=(',', ':'),
    )
    digest = hashlib.sha256(normalized.encode('utf-8')).hexdigest()
    return f'china:map:search:{digest}'


def _search_lock_key(query, city, page, size):
    return f'{_search_cache_key(query, city, page, size)}:lock'


def _coalesce(cache_key, lock_key, loader):
    """Coalesce concurrent cache misses; cache only healthy results.

    Returns ``(value, cacheable)``.  The loader may raise UpstreamError for a
    failed provider; when this happens the caller decides whether an OSM
    fallback is available and its result is never stored.
    """
    missing = object()
    cached = cache.get(cache_key, missing)
    if cached is not missing:
        return cached, False

    token = uuid.uuid4().hex
    acquired = False
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        try:
            acquired = bool(cache.add(lock_key, token, LOCK_TIMEOUT_SECONDS))
        except Exception:
            acquired = True
        if acquired:
            break
        cached = cache.get(cache_key, missing)
        if cached is not missing:
            return cached, False
        if time.monotonic() >= deadline:
            break
        time.sleep(LOCK_POLL_SECONDS)

    if not acquired:
        return loader(), False

    try:
        cached = cache.get(cache_key, missing)
        if cached is not missing:
            return cached, False
        result = loader()
        if result.get('degraded'):
            return result, False
        cache.set(cache_key, result, SEARCH_CACHE_SECONDS)
        return result, True
    finally:
        try:
            if cache.get(lock_key) == token:
                cache.delete(lock_key)
        except Exception:
            pass


def search_places(query, city=None, page=1, size=20):
    """Search POIs with a 10-minute cache for healthy AMap answers.

    The cache key is the normalized ``(q, city, page, size)`` tuple.  A result
    from OSM fallback is returned for that request only and is never cached, so
    the next request retries AMap first.  Concurrent misses for the same key
    share one upstream request.
    """
    cache_key = _search_cache_key(query, city, page, size)
    lock_key = _search_lock_key(query, city, page, size)

    def load():
        return _amap_search(query, city, page, size)

    try:
        result, _ = _coalesce(cache_key, lock_key, load)
        return result
    except UpstreamError:
        return _osm_search(query, city, page, size)


def _amap_reverse(lat, lon):
    gcj_lon, gcj_lat = wgs84_to_gcj02(lon, lat)
    payload = get_upstream_json(AMAP_REVERSE_URL, params={
        'key': amap_api_key(),
        'location': f'{gcj_lon:.12f},{gcj_lat:.12f}',
        'extensions': 'base',
        'radius': 1000,
        'output': 'json',
    })
    if not isinstance(payload, dict) or payload.get('status') != '1':
        raise UpstreamError('AMap reverse geocoding failed.')
    regeocode = payload.get('regeocode')
    if not isinstance(regeocode, dict):
        raise UpstreamError('AMap reverse geocoding returned no address.')
    component = regeocode.get('addressComponent')
    if not isinstance(component, dict):
        component = {}
    street_number = component.get('streetNumber')
    if not isinstance(street_number, dict):
        street_number = {}
    province = _text(component.get('province'))
    return {
        'provider': 'amap',
        'degraded': False,
        'message': None,
        'display_name': _text(regeocode.get('formattedAddress')),
        'province': province,
        'city': _text(component.get('city')) or province,
        'district': _text(component.get('district')),
        'street': _text(component.get('township')) or _text(street_number.get('street')),
        'adcode': _text(component.get('adcode')) or _text(regeocode.get('adcode')),
        'lat': lat,
        'lon': lon,
    }


def _osm_reverse(lat, lon):
    payload = get_upstream_json(OSM_REVERSE_URL, params={
        'lat': lat,
        'lon': lon,
        'format': 'jsonv2',
        'addressdetails': 1,
        'accept-language': 'zh-CN',
        'zoom': 18,
    })
    if not isinstance(payload, dict) or payload.get('error'):
        raise UpstreamError('OSM reverse geocoding failed.')
    address = payload.get('address')
    if not isinstance(address, dict):
        address = {}
    return {
        'provider': 'osm',
        'degraded': True,
        'message': REVERSE_FALLBACK_MESSAGE,
        'display_name': _text(payload.get('display_name')),
        'province': _text(address.get('province')) or _text(address.get('state')),
        'city': (_text(address.get('city')) or _text(address.get('town'))
                 or _text(address.get('municipality')) or _text(address.get('village'))),
        'district': (_text(address.get('city_district')) or _text(address.get('district'))
                     or _text(address.get('county')) or _text(address.get('suburb'))),
        'street': (_text(address.get('road')) or _text(address.get('residential'))
                   or _text(address.get('pedestrian')) or _text(address.get('neighbourhood'))),
        'adcode': None,
        'lat': lat,
        'lon': lon,
    }


def _reverse_cache_key(lat, lon):
    rounded = f'{float(lat):.{REVERSE_CACHE_PRECISION}f},{float(lon):.{REVERSE_CACHE_PRECISION}f}'
    digest = hashlib.sha256(rounded.encode('utf-8')).hexdigest()
    return f'china:map:reverse:{digest}'


def reverse_geocode(lat, lon):
    """Resolve coordinates to an address, caching successful AMap answers for 7 days.

    Only healthy AMap results are cached; an OSM fallback result is returned as
    usual but never pinned, so the next request retries AMap first.  Concurrent
    misses for the same coordinate share one upstream call using the same
    cache-lock single-flight pattern as weather.
    """
    key = _reverse_cache_key(lat, lon)
    lock_key = f'{key}:lock'
    missing = object()

    def read_cache():
        cached = cache.get(key, missing)
        if isinstance(cached, dict) and cached.get('provider') == 'amap':
            result = dict(cached)
            result['lat'] = lat
            result['lon'] = lon
            return result
        return missing

    cached = read_cache()
    if cached is not missing:
        return cached

    token = uuid.uuid4().hex
    acquired = False
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        try:
            acquired = bool(cache.add(lock_key, token, LOCK_TIMEOUT_SECONDS))
        except Exception:
            acquired = True
        if acquired:
            break
        cached = read_cache()
        if cached is not missing:
            return cached
        if time.monotonic() >= deadline:
            break
        time.sleep(LOCK_POLL_SECONDS)

    if not acquired:
        try:
            return _amap_reverse(lat, lon)
        except UpstreamError:
            return _osm_reverse(lat, lon)

    try:
        cached = read_cache()
        if cached is not missing:
            return cached
        try:
            result = _amap_reverse(lat, lon)
        except UpstreamError:
            return _osm_reverse(lat, lon)
        try:
            cache.set(key, result, REVERSE_CACHE_SECONDS)
        except Exception:
            pass
        return result
    finally:
        try:
            if cache.get(lock_key) == token:
                cache.delete(lock_key)
        except Exception:
            pass
