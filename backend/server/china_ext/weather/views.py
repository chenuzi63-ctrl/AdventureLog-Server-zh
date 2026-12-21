"""Authenticated weather and packing-template endpoints."""

import json
from pathlib import Path

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from china_ext.openapi import (
    CHINA_TAG,
    ChinaDetailErrorSerializer,
    PackingTemplateListSerializer,
    WeatherResponseSerializer,
)
from china_ext.utils.http import UpstreamError
from china_ext.throttling import ChinaWeatherThrottle
from .services import WeatherNotFound, get_weather

_NO_CITY = OpenApiResponse(
    response=ChinaDetailErrorSerializer, description='No city or district has weather data.',
)
_UPSTREAM = OpenApiResponse(
    response=ChinaDetailErrorSerializer,
    description='The weather provider failed and no cached data is available.',
)
_TEMPLATES_UNAVAILABLE = OpenApiResponse(
    response=ChinaDetailErrorSerializer,
    description='The bundled packing templates could not be read.',
)


class WeatherQuerySerializer(serializers.Serializer):
    adcode = serializers.RegexField(r'^\d{6}$', required=False)
    city = serializers.CharField(max_length=100, required=False, trim_whitespace=True)

    def validate(self, attrs):
        if not attrs.get('adcode') and not attrs.get('city'):
            raise serializers.ValidationError('adcode 与 city 至少提供一个。')
        return attrs


class WeatherView(APIView):
    throttle_classes = [ChinaWeatherThrottle]
    openapi_tags = [CHINA_TAG]
    serializer_class = WeatherQuerySerializer

    @extend_schema(
        parameters=[WeatherQuerySerializer],
        responses={200: WeatherResponseSerializer, 404: _NO_CITY, 503: _UPSTREAM},
    )
    def get(self, request):
        """Get live weather and a 7-day forecast for a Chinese city

        Send `adcode`, `city`, or both. A district without data falls back to its parent city
        (`fallback_used: true`); when the provider fails, the last good answer is served with
        `stale: true`.
        """
        query = WeatherQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        try:
            result = get_weather(
                query.validated_data.get('adcode'), query.validated_data.get('city')
            )
        except WeatherNotFound:
            return Response({'detail': '未查询到该城市的天气信息。'}, status=status.HTTP_404_NOT_FOUND)
        except UpstreamError:
            return Response(
                {'detail': '天气服务暂不可用，请稍后重试。'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(result)


class PackingTemplatesView(APIView):
    openapi_tags = [CHINA_TAG]

    @extend_schema(responses={200: PackingTemplateListSerializer, 503: _TEMPLATES_UNAVAILABLE})
    def get(self, request):
        """List the bundled pre-trip packing templates

        The templates ship with the server, so this endpoint never calls an outside service.
        """
        path = Path(__file__).resolve().parent.parent / 'data' / 'packing_templates.json'
        try:
            with path.open('r', encoding='utf-8') as template_file:
                payload = json.load(template_file)
            templates = payload['templates']
            if not isinstance(templates, list):
                raise TypeError('templates must be a list')
        except (OSError, ValueError, KeyError, TypeError):
            return Response(
                {'detail': '行前清单模板暂不可用。'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({'templates': templates})
