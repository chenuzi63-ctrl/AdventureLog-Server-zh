"""Small, secret-safe helpers for server-side upstream API calls."""

import os

import requests
from django.conf import settings


class UpstreamError(Exception):
    """An upstream provider is unavailable or returned an unusable response."""


def amap_api_key():
    """Read the AMap key at call time without ever returning it in an error."""
    key = os.getenv('AMAP_API_KEY', '').strip()
    if not key:
        raise UpstreamError('AMap is not configured.')
    return key


def get_upstream_json(url, *, params):
    """Fetch JSON with a bounded timeout and deliberately sanitized failures."""
    timeout = getattr(settings, 'CHINA_UPSTREAM_TIMEOUT', 6)
    try:
        response = requests.get(
            url,
            params=params,
            headers={'User-Agent': 'AdventureLog-China/1.0'},
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError, TypeError):
        # Do not chain the original error: request exceptions can contain a URL
        # with the AMap key in its query string.
        raise UpstreamError('Upstream request failed.') from None
