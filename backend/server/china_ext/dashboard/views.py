"""Authenticated home dashboard with per-module failure isolation."""

import logging

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from china_ext.openapi import CHINA_TAG, HomeDashboardSerializer
from .services import (
    SHANGHAI_TZ,
    build_budget_summary,
    build_footprint_summary,
    build_next_trip,
    build_upcoming_schedule,
)

logger = logging.getLogger(__name__)


def _safe_summary(label, builder, fallback, user):
    try:
        return builder(user)
    except Exception:
        logger.exception('China home dashboard module failed: %s', label)
        return fallback() if callable(fallback) else fallback


class HomeDashboardView(APIView):
    permission_classes = [IsAuthenticated]
    openapi_tags = [CHINA_TAG]

    @extend_schema(responses=HomeDashboardSerializer)
    def get(self, request):
        """Get the China home dashboard

        Every module is built on its own: a failing one becomes `null` (or `[]` for the
        schedule) instead of failing the whole screen.
        """
        return Response({
            'next_trip': _safe_summary('next_trip', build_next_trip, None, request.user),
            'upcoming_schedule': _safe_summary(
                'upcoming_schedule', build_upcoming_schedule, list, request.user,
            ),
            'budget_summary': _safe_summary(
                'budget_summary', build_budget_summary, None, request.user,
            ),
            'footprint_summary': _safe_summary(
                'footprint_summary', build_footprint_summary, None, request.user,
            ),
            'generated_at': timezone.now().astimezone(SHANGHAI_TZ).isoformat(),
        })
