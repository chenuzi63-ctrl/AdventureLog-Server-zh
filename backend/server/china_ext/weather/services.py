"""AMap live/forecast aggregation, city fallback, coalescing cache and stale fallback.

Fresh entries keep the original TTLs (30 minutes for live, 3 hours for the
forecast).  Stale copies last seven days for live data and one day for forecasts so
that AMap QPS limits, timeouts or network failures return the most recent data
instead of an error.  Concurrent requests for the same key are merged with a
per-key cache lock so only one upstream round is issued.  After a failed load a
short backoff marker prevents repeated calls from hammering a rate-limited
upstream while stale data is still available.
"""

import hashlib
import logging
import re
import time
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.utils import timezone

from china_ext.utils.http import UpstreamError, amap_api_key, get_upstream_json
from .resolution import remember_city_adcode, resolve_city_adcode

logger = logging.getLogger(__name__)
SHANGHAI = ZoneInfo('Asia/Shanghai')
AMAP_WEATHER_URL = 'https://restapi.amap.com/v3/weather/weatherInfo'
LIVE_CACHE_SECONDS = 30 * 60
FORECAST_CACHE_SECONDS = 3 * 60 * 60
LIVE_STALE_CACHE_SECONDS = 7 * 24 * 60 * 60
FORECAST_STALE_CACHE_SECONDS = 24 * 60 * 60
LOCK_TIMEOUT_SECONDS = 30
LOCK_WAIT_SECONDS = 15
LOCK_POLL_SECONDS = 0.05
FAILURE_BACKOFF_SECONDS = 10
RETRY_DELAY_SECONDS = 0.4
UPSTREAM_COUNTER_KEY = 'china:weather:upstream:calls'


class WeatherNotFound(Exception):
    """No candidate city has either live or forecast weather."""


def _now_iso():
    return timezone.now().astimezone(SHANGHAI).isoformat()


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


def _cast_date(cast):
    if isinstance(cast, dict):
        try:
            return date.fromisoformat(cast.get('date'))
        except (TypeError, ValueError):
            pass
    return date.min


def _read_stale(kind, stale_key, error):
    entry = cache.get(stale_key)
    if entry is None:
        return None
    if kind == 'forecast' and (not isinstance(entry, dict) or not entry.get('fetched_at')):
        return None
    value, fetched_at = _entry_value(entry)
    if value is None:
        return None
    now = timezone.now()
    try:
        age = int((now - datetime.fromisoformat(fetched_at)).total_seconds())
    except (TypeError, ValueError):
        return None
    if kind == 'forecast':
        # Older deployments wrote seven-day entries. Enforce the new TTL on reads too.
        if age >= FORECAST_STALE_CACHE_SECONDS:
            return None
        today = now.astimezone(SHANGHAI).date()
        casts = value.get('casts') if isinstance(value, dict) else None
        if not isinstance(casts, list) or not casts or _cast_date(casts[-1]) < today:
            return None
    logger.warning(
        'Weather stale fallback kind=%s error=%s age_seconds=%s',
        kind, type(error).__name__, age,
    )
    return value, True, fetched_at


def _cached(kind, identifier, timeout, loader):
    """Return ``(value, stale, fetched_at)`` with single-flight and stale fallback."""
    missing = object()
    key = _cache_key(kind, identifier)
    stale_key = _stale_key(kind, identifier)
    lock_key = _lock_key(kind, identifier)
    fail_key = _fail_key(kind, identifier)

    def read_available():
        entry = cache.get(key, missing)
        if entry is not missing:
            value, fetched_at = _entry_value(entry)
            return value, False, fetched_at
        if cache.get(fail_key):
            error = UpstreamError('Weather upstream is cooling down.')
            stale = _read_stale(kind, stale_key, error)
            if stale is None:
                raise error
            return stale
        return None

    cached = read_available()
    if cached is not None:
        return cached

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
        cached = read_available()
        if cached is not None:
            return cached
        if time.monotonic() >= deadline:
            break
        time.sleep(LOCK_POLL_SECONDS)

    if not acquired:
        error = UpstreamError('Weather upstream is busy.')
        stale = _read_stale(kind, stale_key, error)
        if stale is None:
            raise error
        return stale

    try:
        cached = read_available()
        if cached is not None:
            return cached
        try:
            value = loader(identifier)
        except UpstreamError as exc:
            try:
                cache.set(fail_key, 1, FAILURE_BACKOFF_SECONDS)
            except Exception:
                pass
            stale = _read_stale(kind, stale_key, exc)
            if stale is not None:
                return stale
            raise
        fetched_at = _now_iso()
        entry = {'value': value, 'fetched_at': fetched_at}
        cache.set(key, entry, timeout)
        if value is not None:
            stale_ttl = FORECAST_STALE_CACHE_SECONDS if kind == 'forecast' else LIVE_STALE_CACHE_SECONDS
            cache.set(stale_key, entry, stale_ttl)
        return value, False, fetched_at
    finally:
        try:
            if cache.get(lock_key) == token:
                cache.delete(lock_key)
        except Exception:
            pass


def _warn_amap_failure(kind, payload, key):
    fields = payload if isinstance(payload, dict) else {}

    def safe_field(name, pattern):
        text = str(fields.get(name, ''))
        if key.lower() in text.lower() or not re.fullmatch(pattern, text):
            return '-'
        return text

    logger.warning(
        'AMap weather failure kind=%s status=%s info=%s infocode=%s',
        kind, safe_field('status', r'[0-9]'), safe_field('info', r'[A-Z_0-9]{1,64}'),
        safe_field('infocode', r'[0-9]{5}'),
    )


def _request_weather(identifier, extensions):
    key = amap_api_key()
    params = {'key': key, 'city': identifier, 'extensions': extensions, 'output': 'json'}
    for attempt in range(2):
        _record_upstream_call()
        try:
            payload = get_upstream_json(AMAP_WEATHER_URL, params=params)
            if isinstance(payload, dict) and payload.get('status') == '1':
                return payload
            _warn_amap_failure('live' if extensions == 'base' else 'forecast', payload, key)
            raise UpstreamError('AMap weather request failed.')
        except UpstreamError:
            if attempt:
                raise
            time.sleep(RETRY_DELAY_SECONDS)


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
    # Even a fresh three-hour entry can span midnight in Shanghai.
    today = timezone.now().astimezone(SHANGHAI).date()
    return [{
        'date': _text(cast.get('date')),
        'week': _week(cast.get('week')),
        'day_weather': _text(cast.get('dayweather')),
        'night_weather': _text(cast.get('nightweather')),
        'high_c': _integer(cast.get('daytemp')),
        'low_c': _integer(cast.get('nighttemp')),
        'day_wind': _day_wind(cast),
    } for cast in casts if _cast_date(cast) >= today]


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
        upstream_error = None
        try:
            live_raw, live_stale, live_fetched = _cached(
                'live', identifier, LIVE_CACHE_SECONDS, _fetch_live
            )
        except UpstreamError as exc:
            upstream_error = exc
            live_raw, live_stale, live_fetched = None, False, None
        try:
            forecast_raw, forecast_stale, forecast_fetched = _cached(
                'forecast', identifier, FORECAST_CACHE_SECONDS, _fetch_forecast
            )
        except UpstreamError as exc:
            upstream_error = exc
            forecast_raw, forecast_stale, forecast_fetched = None, False, None

        forecasts = _forecast_payload(forecast_raw)
        if not forecasts:
            forecast_raw, forecast_stale = None, False
        if live_raw is None and forecast_raw is None:
            if upstream_error is not None:
                raise upstream_error
            continue
        resolved_adcode = (
            _text((live_raw or {}).get('adcode'))
            or _text((forecast_raw or {}).get('adcode'))
            or (identifier if identifier.isdigit() and len(identifier) == 6 else None)
        )
        if city and resolved_adcode and resolved_adcode.isdigit() and len(resolved_adcode) == 6:
            remember_city_adcode(city, resolved_adcode)
        timestamps = [
            fetched for raw, fetched in ((live_raw, live_fetched), (forecast_raw, forecast_fetched))
            if raw is not None and fetched
        ]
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
            'updated_at': min(timestamps, key=datetime.fromisoformat) if timestamps else _now_iso(),
            'live': _live_payload(live_raw),
            'forecasts': forecasts,
        }
    raise WeatherNotFound('No weather found for the requested city.')
