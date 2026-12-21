from django.conf import settings

from core.throttling import ConditionalUserRateThrottle


class ChinaConditionalRateThrottle(ConditionalUserRateThrottle):
    """Scoped throttle controlled by ENABLE_RATE_LIMITS and RATE_LIMIT_RATES."""

    def get_rate(self):
        if not getattr(settings, 'ENABLE_RATE_LIMITS', False):
            return None
        rates = getattr(settings, 'RATE_LIMIT_RATES', {}) or {}
        if self.scope in rates:
            return rates[self.scope]
        return super().get_rate()


class ChinaMapSearchThrottle(ChinaConditionalRateThrottle):
    scope = 'china_map_search'


class ChinaMapReverseThrottle(ChinaConditionalRateThrottle):
    scope = 'china_map_reverse'


class ChinaWeatherThrottle(ChinaConditionalRateThrottle):
    scope = 'china_weather'
