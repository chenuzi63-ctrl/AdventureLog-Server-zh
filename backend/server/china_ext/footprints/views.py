"""Authenticated, user-isolated footprint REST endpoints."""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, Max
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from china_ext.openapi import (
    CHINA_TAG,
    FootprintAnnualReportSerializer,
    FootprintSummarySerializer,
    ScenicFootprintListSerializer,
    TransportFootprintListSerializer,
)
from china_ext.scenic.models import ScenicSpot
from china_ext.transport_catalog.services import transport_entries
from .models import FootprintCheckIn
from .serializers import FootprintCheckInSerializer
from .services import build_annual_report, build_footprint_summary

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')

_DELETED = OpenApiResponse(description='The check-in was deleted.')
_LEVEL_PARAMETER = OpenApiParameter(
    'level', str, OpenApiParameter.QUERY, required=False,
    description='Only `5A` or `4A` spots.',
)
_CHECKED_IN_PARAMETER = OpenApiParameter(
    'checked_in', bool, OpenApiParameter.QUERY, required=False,
    description='`true` for spots you have visited, `false` for the rest. Omit for all.',
)
_PROVINCE_PARAMETER = OpenApiParameter(
    'province', str, OpenApiParameter.QUERY, required=False,
    description='A 6-digit province adcode, e.g. `510000`.',
)
_KIND_PARAMETER = OpenApiParameter(
    'kind', str, OpenApiParameter.QUERY, required=True,
    description='`rail_line` for high-speed rail lines, `national_road` for national roads.',
)
_YEAR_PARAMETER = OpenApiParameter(
    'year', str, OpenApiParameter.QUERY, required=False,
    description='The year as `YYYY`. Defaults to the current year in Asia/Shanghai.',
)


def _optional_bool(value, field='checked_in'):
    if value is None:
        return None
    normalized = str(value).strip().lower()
    if normalized in ('1', 'true', 'yes'):
        return True
    if normalized in ('0', 'false', 'no'):
        return False
    raise ValidationError({field: '仅支持 true 或 false。'})


def _checkin_stats(user, kind):
    return {
        row['target_code']: row
        for row in FootprintCheckIn.objects.filter(user=user, kind=kind)
        .values('target_code')
        .annotate(visit_count=Count('id'), last_visited_date=Max('visited_date'))
    }


class FootprintSummaryView(APIView):
    permission_classes = [IsAuthenticated]
    openapi_tags = [CHINA_TAG]

    @extend_schema(responses=FootprintSummarySerializer)
    def get(self, request):
        """Get your China footprint summary

        Counts use distinct targets, so visiting the same place twice never lights it twice.
        """
        return Response(build_footprint_summary(request.user))


class ScenicFootprintListView(APIView):
    permission_classes = [IsAuthenticated]
    openapi_tags = [CHINA_TAG]

    @extend_schema(
        parameters=[_LEVEL_PARAMETER, _CHECKED_IN_PARAMETER, _PROVINCE_PARAMETER],
        responses=ScenicFootprintListSerializer,
    )
    def get(self, request):
        """List 5A and 4A scenic spots with your check-in status

        The whole catalogue is returned unless you filter it; coordinates are WGS-84.
        """
        level = request.query_params.get('level')
        if level is not None and level not in ScenicSpot.Level.values:
            raise ValidationError({'level': '仅支持 5A 或 4A。'})
        checked_in = _optional_bool(request.query_params.get('checked_in'))
        spots = ScenicSpot.objects.all()
        if level:
            spots = spots.filter(level=level)
        province = request.query_params.get('province')
        if province:
            spots = spots.filter(province_adcode=province)
        stats = _checkin_stats(request.user, FootprintCheckIn.Kind.SCENIC)
        results = []
        for spot in spots:
            stat = stats.get(spot.code)
            if checked_in is not None and bool(stat) is not checked_in:
                continue
            results.append({
                'code': spot.code,
                'name': spot.name,
                'level': spot.level,
                'province_adcode': spot.province_adcode,
                'city_adcode': spot.city_adcode,
                'region_text': spot.region_text,
                'longitude': spot.location.x,
                'latitude': spot.location.y,
                'checked_in': bool(stat),
                'visit_count': stat['visit_count'] if stat else 0,
                'last_visited_date': stat['last_visited_date'] if stat else None,
            })
        return Response({'count': len(results), 'results': results})


class TransportFootprintListView(APIView):
    permission_classes = [IsAuthenticated]
    openapi_tags = [CHINA_TAG]

    @extend_schema(parameters=[_KIND_PARAMETER], responses=TransportFootprintListSerializer)
    def get(self, request):
        """List high-speed rail lines or national roads with your check-in status

        `kind` picks the catalogue: `rail_line` or `national_road`.
        """
        kind = request.query_params.get('kind')
        if kind not in ('rail_line', 'national_road'):
            raise ValidationError({'kind': '仅支持 rail_line 或 national_road。'})
        stats = _checkin_stats(request.user, kind)
        results = []
        for entry in transport_entries(kind):
            stat = stats.get(entry['code'])
            results.append({
                **entry,
                'kind': kind,
                'checked_in': bool(stat),
                'visit_count': stat['visit_count'] if stat else 0,
                'last_visited_date': stat['last_visited_date'] if stat else None,
            })
        return Response({'kind': kind, 'count': len(results), 'results': results})


class FootprintCheckInView(APIView):
    permission_classes = [IsAuthenticated]
    openapi_tags = [CHINA_TAG]

    @extend_schema(
        request=FootprintCheckInSerializer,
        responses={200: FootprintCheckInSerializer, 201: FootprintCheckInSerializer},
    )
    def post(self, request):
        """Check in to a China footprint target

        Sending the same target, date and location again updates that row (`200`) instead of
        creating a second one (`201`). `target_code` must exist in the China catalogue.
        """
        serializer = FootprintCheckInSerializer(
            data=request.data, context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        lookup = {
            'user': request.user,
            'kind': values['kind'],
            'target_code': values['target_code'],
            'visited_date': values['visited_date'],
            'location': values.get('location'),
        }
        with transaction.atomic():
            checkin, created = FootprintCheckIn.objects.get_or_create(
                **lookup,
                defaults={
                    'source': FootprintCheckIn.Source.MANUAL,
                    'note': values.get('note', ''),
                },
            )
            if not created:
                changed = []
                if checkin.source != FootprintCheckIn.Source.MANUAL:
                    checkin.source = FootprintCheckIn.Source.MANUAL
                    changed.append('source')
                if 'note' in values and checkin.note != values['note']:
                    checkin.note = values['note']
                    changed.append('note')
                if changed:
                    checkin.save(update_fields=(*changed, 'updated_at'))
        output = FootprintCheckInSerializer(checkin, context={'request': request})
        return Response(
            output.data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class FootprintCheckInDetailView(APIView):
    permission_classes = [IsAuthenticated]
    openapi_tags = [CHINA_TAG]

    @extend_schema(responses={204: _DELETED})
    def delete(self, request, checkin_id):
        """Delete one of your check-ins

        Only your own check-ins can be deleted.
        """
        checkin = get_object_or_404(
            FootprintCheckIn, pk=checkin_id, user=request.user,
        )
        checkin.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FootprintAnnualReportView(APIView):
    permission_classes = [IsAuthenticated]
    openapi_tags = [CHINA_TAG]

    @extend_schema(parameters=[_YEAR_PARAMETER], responses=FootprintAnnualReportSerializer)
    def get(self, request):
        """Get your China travel report for a year

        Aggregates only: no coordinates, notes or addresses are returned.
        """
        raw_year = request.query_params.get('year')
        if raw_year is None:
            year = datetime.now(SHANGHAI_TZ).year
        else:
            if not re.fullmatch(r'\d{4}', raw_year):
                raise ValidationError({'year': '年份必须使用 YYYY 格式。'})
            year = int(raw_year)
            if not 1 <= year <= 9999:
                raise ValidationError({'year': '年份超出有效范围。'})
        return Response(build_annual_report(request.user, year))
