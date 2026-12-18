"""Authenticated weather and packing-template endpoints."""

import json
from pathlib import Path

from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from china_ext.utils.http import UpstreamError
from .services import WeatherNotFound, get_weather


class WeatherQuerySerializer(serializers.Serializer):
    adcode = serializers.RegexField(r'^\d{6}$', required=False)
    city = serializers.CharField(max_length=100, required=False, trim_whitespace=True)

    def validate(self, attrs):
        if not attrs.get('adcode') and not attrs.get('city'):
            raise serializers.ValidationError('adcode 与 city 至少提供一个。')
        return attrs


class WeatherView(APIView):
    def get(self, request):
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
    def get(self, request):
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
