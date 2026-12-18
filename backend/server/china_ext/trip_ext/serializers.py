"""Contract serializers; naive API datetimes default to Asia/Shanghai."""

from zoneinfo import ZoneInfo

from rest_framework import serializers

from .models import LocationExtension, LodgingExtension, TransportationExtension


class ShanghaiDateTimeField(serializers.DateTimeField):
    def default_timezone(self):
        return ZoneInfo('Asia/Shanghai')


class TransportationExtensionSerializer(serializers.ModelSerializer):
    boarding_time = ShanghaiDateTimeField(required=False, allow_null=True)

    class Meta:
        model = TransportationExtension
        fields = (
            'transport_mode', 'terminal_or_waiting_area', 'gate', 'seat',
            'boarding_time', 'highway_or_distance_note', 'booking_note',
        )


class LodgingExtensionSerializer(serializers.ModelSerializer):
    class Meta:
        model = LodgingExtension
        fields = ('room_type', 'phone', 'nearby_transit', 'booking_channel_note')


class LocationExtensionSerializer(serializers.ModelSerializer):
    reservation_time = ShanghaiDateTimeField(required=False, allow_null=True)

    class Meta:
        model = LocationExtension
        fields = (
            'reservation_required', 'reservation_platform', 'reservation_time',
            'opening_hours', 'ticket_price_note',
        )
