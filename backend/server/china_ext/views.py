"""Public, lightweight endpoints for the China edition extension."""

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET


def _postgis_ready():
    """Return whether the default database can execute a PostGIS query."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT PostGIS_Version()')
            result = cursor.fetchone()
        return bool(result and result[0])
    except Exception:
        # Health probes must not expose database details or interrupt the endpoint.
        return False


@require_GET
def health_check(request):
    """Report extension health without exposing configuration or exceptions."""
    return JsonResponse({
        'status': 'ok',
        'edition': 'china',
        'postgis_ready': _postgis_ready(),
    })
