"""Authenticated REST endpoints for the map provider proxies."""

from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from china_ext.utils.http import UpstreamError
from .services import reverse_geocode, search_places


class MapSearchQuerySerializer(serializers.Serializer):
    q = serializers.CharField(max_length=200, trim_whitespace=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=False)
    page = serializers.IntegerField(required=False, default=1, min_value=1, max_value=100)
    size = serializers.IntegerField(required=False, default=20, min_value=1, max_value=25)


class MapReverseQuerySerializer(serializers.Serializer):
    lat = serializers.FloatField()
    lon = serializers.FloatField()

    def validate_lat(self, value):
        if not -90 <= value <= 90:
            raise serializers.ValidationError('纬度必须在 -90 到 90 之间。')
        return value

    def validate_lon(self, value):
        if not -180 <= value <= 180:
            raise serializers.ValidationError('经度必须在 -180 到 180 之间。')
        return value


class MapSearchView(APIView):
    def get(self, request):
        query = MapSearchQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        values = query.validated_data
        try:
            result = search_places(
                values['q'], values.get('city'), values['page'], values['size']
            )
        except UpstreamError:
            result = {
                'provider': 'osm',
                'degraded': True,
                'message': '地图服务暂不可用，请稍后重试',
                'results': [],
            }
            return Response(result, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(result)


class MapReverseView(APIView):
    def get(self, request):
        query = MapReverseQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        lat, lon = query.validated_data['lat'], query.validated_data['lon']
        try:
            return Response(reverse_geocode(lat, lon))
        except UpstreamError:
            return Response({
                'provider': 'osm',
                'degraded': True,
                'message': '地图服务暂不可用，请稍后重试',
                'display_name': None,
                'province': None,
                'city': None,
                'district': None,
                'street': None,
                'adcode': None,
                'lat': lat,
                'lon': lon,
            }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
