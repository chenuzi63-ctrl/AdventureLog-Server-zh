"""AMap live/forecast aggregation, city fallback, coalescing cache and stale fallback.

Fresh entries keep the original TTLs (30 minutes for live, 3 hours for the
forecast).  A seven-day stale copy is kept alongside each successful payload so
that AMap QPS limits, timeouts or network failures return the most recent data
instead of an error.  Concurrent requests for the same key are merged with a
per-key cache lock so only one upstream round is issued.  After a failed load a
short backoff marker prevents repeated calls from hammering a rate-limited
upstream while stale data is still available.
"""

import hashlib
import time
import uuid
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.utils import timezone

from china_ext.utils.http import UpstreamError, amap_api_key, get_upstream_json
from .resolution import remember_city_adcode, resolve_city_adcode

AMAP_WEATHER_URL = 'https://restapi.amap.com/v3/weather/weatherInfo'
LIVE_CACHE_SECONDS = 30 * 60
FORECAST_CACHE_SECONDS = 3 * 60 * 60
STALE_CACHE_SECONDS = 7 * 24 * 60 * 60
LOCK_TIMEOUT_SECONDS = 30
LOCK_WAIT_SECONDS = 15
LOCK_POLL_SECONDS = 0.05
FAILURE_BACKOFF_SECONDS = 30
UPSTREAM_COUNTER_KEY = 'china:weather:upstream:calls'


class WeatherNotFound(Exception):
    """No candidate city has either live or forecast weather."""


def _now_iso():
    return timezone.now().astimezone(ZoneInfo('Asia/Shanghai')).isoformat()


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _integer(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _cache_key(kind, identifier):
    digest = hashlib.sha256(f'{kind}:{identifier.strip().lower()}'.encode('utf-8')).hexdigest()
    return f'china:weather:{kind}:{digest}'


def _stale_key(kind, identifier):
    return _cache_key(f'stale:{kind}', identifier)


def _lock_key(kind, identifier):
    return _cache_key(f'lock:{kind}', identifier)


def _fail_key(kind, identifier):
    return _cache_key(f'fail:{kind}', identifier)


def _record_upstream_call():
    """Best-effort counter so cache efficiency can be verified in production."""
    try:
        if not cache.add(UPSTREAM_COUNTER_KEY, 1, None):
            cache.incr(UPSTREAM_COUNTER_KEY)
    except Exception:
        pass


def _entry_value(entry):
    if isinstance(entry, dict) and 'value' in entry:
        return entry['value'], entry.get('fetched_at') or _now_iso()
    return entry, _now_iso()


def _read_fresh(key, missing):
    entry = cache.get(key, missing)
    if entry is missing:
        return missing
    value, fetched_at = _entry_value(entry)
    return value, False, fetched_at


def _read_stale(stale_key, missing):
    entry = cache.get(stale_key, missing)
    if entry is missing:
        return missing
    value, fetched_at = _entry_value(entry)
    if value is None:
        return missing
    return value, True, fetched_at


def _cached(kind, identifier, timeout, loader):
    """Return ``(value, stale, fetched_at)`` with single-flight and stale fallback."""
    missing = object()
    key = _cache_key(kind, identifier)
    stale_key = _stale_key(kind, identifier)
    lock_key = _lock_key(kind, identifier)
    fail_key = _fail_key(kind, identifier)

    fresh = _read_fresh(key, missing)
    if fresh is not missing:
        return fresh

    if cache.get(fail_key):
        stale = _read_stale(stale_key, missing)
        if stale is not missing:
            return stale

    token = uuid.uuid4().hex
    acquired = False
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        try:
            acquired = bool(cache.add(lock_key, token, LOCK_TIMEOUT_SECONDS))
        except Exception:
            acquired = True  # cache backend unavailable: proceed without coalescing
        if acquired:
            break
        fresh = _read_fresh(key, missing)
        if fresh is not missing:
            return fresh
        stale = _read_stale(stale_key, missing)
        if stale is not missing and cache.get(fail_key):
            return stale
        if time.monotonic() >= deadline:
            break
        time.sleep(LOCK_POLL_SECONDS)

    if not acquired:
        stale = _read_stale(stale_key, missing)
        if stale is not missing:
            return stale
        raise UpstreamError('Weather upstream is busy.')

    try:
        fresh = _read_fresh(key, missing)
        if fresh is not missing:
            return fresh
        if cache.get(fail_key):
            stale = _read_stale(stale_key, missing)
            if stale is not missing:
                return stale
            raise UpstreamError('Weather upstream is cooling down.')
        value = loader(identifier)
        fetched_at = _now_iso()
        entry = {'value': value, 'fetched_at': fetched_at}
        cache.set(key, entry, timeout)
        if value is not None:
            cache.set(stale_key, entry, STALE_CACHE_SECONDS)
        return value, False, fetched_at
    except UpstreamError:
        try:
            cache.set(fail_key, 1, FAILURE_BACKOFF_SECONDS)
        except Exception:
            pass
        stale = _read_stale(stale_key, missing)
        if stale is not missing:
            return stale
        raise
    finally:
        try:
            if cache.get(lock_key) == token:
                cache.delete(lock_key)
        except Exception:
            pass


def _request_weather(identifier, extensions):
    key = amap_api_key()
    _record_upstream_call()
    payload = get_upstream_json(AMAP_WEATHER_URL, params={
        'key': key,
        'city': identifier,
        'extensions': extensions,
        'output': 'json',
    })
    if not isinstance(payload, dict) or payload.get('status') != '1':
        raise UpstreamError('AMap weather request failed.')
    return payload


def _fetch_live(identifier):
    payload = _request_weather(identifier, 'base')
    lives = payload.get('lives')
    if isinstance(lives, list) and lives and isinstance(lives[0], dict):
        return lives[0]
    return None


def _fetch_forecast(identifier):
    payload = _request_weather(identifier, 'all')
    forecasts = payload.get('forecasts')
    if isinstance(forecasts, list) and forecasts and isinstance(forecasts[0], dict):
        return forecasts[0]
    return None


def _live_payload(raw):
    if raw is None:
        return None
    return {
        'weather': _text(raw.get('weather')),
        'temperature_c': _integer(raw.get('temperature')),
        'wind_direction': _text(raw.get('winddirection')),
        'wind_power': _text(raw.get('windpower')),
        'humidity_pct': _integer(raw.get('humidity')),
    }


def _week(value):
    return {
        '1': '周一', '2': '周二', '3': '周三', '4': '周四',
        '5': '周五', '6': '周六', '7': '周日',
    }.get(str(value), _text(value))


def _day_wind(cast):
    wind = _text(cast.get('daywind'))
    power = _text(cast.get('daypower'))
    if wind and not wind.endswith(('风', '风向')):
        wind += '风'
    if power and not power.endswith('级'):
        power += '级'
    return ' '.join(part for part in (wind, power) if part) or None


def _forecast_payload(raw):
    if raw is None:
        return []
    casts = raw.get('casts')
    if not isinstance(casts, list):
        return []
    return [{
        'date': _text(cast.get('date')),
        'week': _week(cast.get('week')),
        'day_weather': _text(cast.get('dayweather')),
        'night_weather': _text(cast.get('nightweather')),
        'high_c': _integer(cast.get('daytemp')),
        'low_c': _integer(cast.get('nighttemp')),
        'day_wind': _day_wind(cast),
    } for cast in casts if isinstance(cast, dict)]


def get_weather(adcode=None, city=None):
    candidates = []
    if adcode:
        candidates.append(adcode)
        parent_adcode = f'{adcode[:4]}00'
        if parent_adcode != adcode:
            candidates.append(parent_adcode)
    if city and city not in candidates:
        resolved_city_adcode = resolve_city_adcode(city)
        if resolved_city_adcode and resolved_city_adcode not in candidates:
            candidates.append(resolved_city_adcode)
        if city not in candidates:
            candidates.append(city)

    for index, identifier in enumerate(candidates):
        live_raw, live_stale, live_fetched = _cached(
            'live', identifier, LIVE_CACHE_SECONDS, _fetch_live
        )
        try:
            forecast_raw, forecast_stale, forecast_fetched = _cached(
                'forecast', identifier, FORECAST_CACHE_SECONDS, _fetch_forecast
            )
        except UpstreamError:
            if live_raw is None:
                raise
            forecast_raw, forecast_stale, forecast_fetched = None, False, None
        if live_raw is None and forecast_raw is None:
            continue
        resolved_adcode = (
            _text((live_raw or {}).get('adcode'))
            or _text((forecast_raw or {}).get('adcode'))
            or (identifier if identifier.isdigit() and len(identifier) == 6 else None)
        )
        if city and resolved_adcode and resolved_adcode.isdigit() and len(resolved_adcode) == 6:
            remember_city_adcode(city, resolved_adcode)
        return {
            'provider': 'amap',
            'resolved_adcode': resolved_adcode,
            'city': (
                _text((live_raw or {}).get('city'))
                or _text((forecast_raw or {}).get('city'))
                or city
                or identifier
            ),
            'fallback_used': index > 0,
            'stale': live_stale or forecast_stale,
            'updated_at': (
                live_fetched if live_raw is not None else forecast_fetched
            ) or _now_iso(),
            'live': _live_payload(live_raw),
            'forecasts': _forecast_payload(forecast_raw),
        }
    raise WeatherNotFound('No weather found for the requested city.')
