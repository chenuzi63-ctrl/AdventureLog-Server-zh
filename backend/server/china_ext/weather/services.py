"""AMap live/forecast aggregation, city fallback, and independent cache TTLs."""

import hashlib
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.utils import timezone

from china_ext.utils.http import UpstreamError, amap_api_key, get_upstream_json

AMAP_WEATHER_URL = 'https://restapi.amap.com/v3/weather/weatherInfo'
LIVE_CACHE_SECONDS = 30 * 60
FORECAST_CACHE_SECONDS = 3 * 60 * 60


class WeatherNotFound(Exception):
    """No candidate city has either live or forecast weather."""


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


def _cached(kind, identifier, timeout, loader):
    missing = object()
    key = _cache_key(kind, identifier)
    value = cache.get(key, missing)
    if value is not missing:
        return value
    value = loader(identifier)
    cache.set(key, value, timeout)
    return value


def _request_weather(identifier, extensions):
    payload = get_upstream_json(AMAP_WEATHER_URL, params={
        'key': amap_api_key(),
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
        candidates.append(city)

    for index, identifier in enumerate(candidates):
        live_raw = _cached('live', identifier, LIVE_CACHE_SECONDS, _fetch_live)
        forecast_raw = _cached(
            'forecast', identifier, FORECAST_CACHE_SECONDS, _fetch_forecast
        )
        if live_raw is None and forecast_raw is None:
            continue
        resolved_adcode = (
            _text((live_raw or {}).get('adcode'))
            or _text((forecast_raw or {}).get('adcode'))
            or (identifier if identifier.isdigit() and len(identifier) == 6 else None)
        )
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
            'updated_at': timezone.now().astimezone(ZoneInfo('Asia/Shanghai')).isoformat(),
            'live': _live_payload(live_raw),
            'forecasts': _forecast_payload(forecast_raw),
        }
    raise WeatherNotFound('No weather found for the requested city.')
