"""Validation for manual footprint check-ins."""

from datetime import datetime
from zoneinfo import ZoneInfo

from rest_framework import serializers

from adventures.models import Location
from china_ext.regions.models import ChinaRegion
from china_ext.scenic.models import ScenicSpot
from china_ext.transport_catalog.services import transport_target_exists
from .models import FootprintCheckIn

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')


def shanghai_today():
    return datetime.now(SHANGHAI_TZ).date()


class FootprintCheckInSerializer(serializers.ModelSerializer):
    location_id = serializers.PrimaryKeyRelatedField(
        source='location',
        queryset=Location.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = FootprintCheckIn
        fields = (
            'id', 'kind', 'target_code', 'source', 'visited_date',
            'location_id', 'note', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'source', 'created_at', 'updated_at')
        extra_kwargs = {
            'visited_date': {'required': False, 'default': shanghai_today},
        }

    def validate_target_code(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('目标编码不能为空。')
        return value

    def validate(self, attrs):
        kind = attrs['kind']
        code = attrs['target_code']
        exists = False
        if kind == FootprintCheckIn.Kind.REGION:
            exists = ChinaRegion.objects.filter(adcode=code).exists()
        elif kind == FootprintCheckIn.Kind.SCENIC:
            exists = ScenicSpot.objects.filter(code=code).exists()
        else:
            exists = transport_target_exists(kind, code)
        if not exists:
            raise serializers.ValidationError({'target_code': '目标不在中国足迹目录中。'})

        location = attrs.get('location')
        if location is not None and location.user_id != self.context['request'].user.id:
            raise serializers.ValidationError({'location_id': '不能关联其他用户的地点。'})
        return attrs
