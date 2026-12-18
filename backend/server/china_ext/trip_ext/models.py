"""One-to-one China-specific additions to official AdventureLog trip records."""

from django.db import models


class TransportationExtension(models.Model):
    TRANSPORT_MODES = (
        ('high_speed_rail', '高铁'),
        ('train', '动车/普速'),
        ('flight', '飞机'),
        ('metro', '地铁'),
        ('bus', '公交/大巴'),
        ('self_drive', '自驾'),
        ('walk', '步行'),
        ('other', '其他'),
    )

    transportation = models.OneToOneField(
        'adventures.Transportation', on_delete=models.CASCADE, related_name='china_ext'
    )
    transport_mode = models.CharField(
        max_length=30, choices=TRANSPORT_MODES, null=True, blank=True
    )
    terminal_or_waiting_area = models.CharField(max_length=200, null=True, blank=True)
    gate = models.CharField(max_length=50, null=True, blank=True)
    seat = models.CharField(max_length=100, null=True, blank=True)
    boarding_time = models.DateTimeField(null=True, blank=True)
    highway_or_distance_note = models.CharField(max_length=200, null=True, blank=True)
    booking_note = models.TextField(null=True, blank=True)


class LodgingExtension(models.Model):
    lodging = models.OneToOneField(
        'adventures.Lodging', on_delete=models.CASCADE, related_name='china_ext'
    )
    room_type = models.CharField(max_length=200, null=True, blank=True)
    phone = models.CharField(max_length=50, null=True, blank=True)
    nearby_transit = models.CharField(max_length=300, null=True, blank=True)
    booking_channel_note = models.TextField(null=True, blank=True)


class LocationExtension(models.Model):
    location = models.OneToOneField(
        'adventures.Location', on_delete=models.CASCADE, related_name='china_ext'
    )
    reservation_required = models.BooleanField(null=True, blank=True, default=None)
    reservation_platform = models.CharField(max_length=200, null=True, blank=True)
    reservation_time = models.DateTimeField(null=True, blank=True)
    opening_hours = models.CharField(max_length=300, null=True, blank=True)
    ticket_price_note = models.CharField(max_length=300, null=True, blank=True)
