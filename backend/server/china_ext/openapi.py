"""Response and request shapes for the China edition endpoints.

Every view in ``china_ext`` is a plain ``APIView`` that builds its body by hand, so
drf-spectacular cannot guess a serializer.  These serializers describe exactly what
those views return; ``china_ext`` views reference them through ``extend_schema``.
"""

from rest_framework import serializers

from china_ext.budgets.serializers import TripBudgetSerializer, TripExpenseSerializer
from china_ext.footprints.serializers import FootprintCheckInSerializer
from china_ext.trip_ext.serializers import (
    LocationExtensionSerializer,
    LodgingExtensionSerializer,
    TransportationExtensionSerializer,
)

CHINA_TAG = 'china'


class ChinaDetailErrorSerializer(serializers.Serializer):
    """The body of the China endpoints that answer with a message only."""

    detail = serializers.CharField(help_text='A message that can be shown to the user.')


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------
class BudgetCategoryRowSerializer(serializers.Serializer):
    category = serializers.CharField(help_text='One of the expense categories, e.g. `transport`.')
    total_spent_cents = serializers.IntegerField(help_text='Spent in this category, in CNY cents.')
    limit_cents = serializers.IntegerField(
        allow_null=True, help_text='The limit set for this category, or `null` when there is none.',
    )
    remaining_cents = serializers.IntegerField(
        allow_null=True, help_text='`limit_cents` minus `total_spent_cents`, or `null` without a limit.',
    )
    is_over_limit = serializers.BooleanField()


class TripBudgetPayloadSerializer(serializers.Serializer):
    trip_id = serializers.UUIDField()
    currency = serializers.CharField(help_text='Always `CNY`; every amount is in cents.')
    total_budget_cents = serializers.IntegerField()
    total_spent_cents = serializers.IntegerField()
    remaining_cents = serializers.IntegerField(help_text='Negative when the trip is over budget.')
    is_over_budget = serializers.BooleanField()
    by_category = BudgetCategoryRowSerializer(many=True)
    category_limits_json = serializers.DictField(
        child=serializers.IntegerField(), help_text='Limits per category, in CNY cents.',
    )
    note = serializers.CharField(allow_blank=True)
    updated_at = serializers.DateTimeField(allow_null=True)


class TripExpenseListSerializer(serializers.Serializer):
    trip_id = serializers.UUIDField()
    count = serializers.IntegerField()
    results = TripExpenseSerializer(many=True)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
class NextTripSerializer(serializers.Serializer):
    trip_id = serializers.UUIDField()
    title = serializers.CharField()
    destination = serializers.CharField(allow_null=True)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    status = serializers.ChoiceField(choices=['active', 'upcoming'])
    days_offset = serializers.IntegerField(help_text='Days until the trip starts; `0` while it is active.')
    checklist_done = serializers.IntegerField()
    checklist_total = serializers.IntegerField()


class ScheduleItemSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=['transport', 'lodging', 'attraction'])
    id = serializers.UUIDField()
    trip_id = serializers.UUIDField()
    title = serializers.CharField()
    date = serializers.DateField()
    start_at = serializers.DateTimeField(allow_null=True)
    end_at = serializers.DateTimeField(allow_null=True)
    location = serializers.CharField(allow_null=True)


class BudgetSummarySerializer(serializers.Serializer):
    trip_id = serializers.UUIDField()
    currency = serializers.CharField()
    total_budget_cents = serializers.IntegerField()
    total_spent_cents = serializers.IntegerField()
    remaining_cents = serializers.IntegerField()
    is_over_budget = serializers.BooleanField()


class FootprintSummarySerializer(serializers.Serializer):
    provinces_count = serializers.IntegerField()
    provinces_total = serializers.IntegerField(help_text='Always `34`.')
    cities_count = serializers.IntegerField()
    districts_count = serializers.IntegerField()
    scenic_5a_count = serializers.IntegerField()
    scenic_4a_count = serializers.IntegerField()
    rail_lines_count = serializers.IntegerField()
    national_roads_count = serializers.IntegerField()
    province_adcodes = serializers.ListField(child=serializers.CharField())


class HomeDashboardSerializer(serializers.Serializer):
    next_trip = NextTripSerializer(allow_null=True)
    upcoming_schedule = ScheduleItemSerializer(many=True)
    budget_summary = BudgetSummarySerializer(allow_null=True)
    footprint_summary = FootprintSummarySerializer(allow_null=True)
    generated_at = serializers.DateTimeField()


# ---------------------------------------------------------------------------
# Footprints
# ---------------------------------------------------------------------------
class ScenicFootprintSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    level = serializers.ChoiceField(choices=['5A', '4A'])
    province_adcode = serializers.CharField()
    city_adcode = serializers.CharField(allow_blank=True)
    region_text = serializers.CharField(allow_blank=True)
    longitude = serializers.FloatField(help_text='WGS-84 longitude.')
    latitude = serializers.FloatField(help_text='WGS-84 latitude.')
    checked_in = serializers.BooleanField()
    visit_count = serializers.IntegerField()
    last_visited_date = serializers.DateField(allow_null=True)


class ScenicFootprintListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    results = ScenicFootprintSerializer(many=True)


class TransportFootprintSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    start_city = serializers.CharField(required=False, allow_null=True)
    end_city = serializers.CharField(required=False, allow_null=True)
    region_hint = serializers.CharField(required=False, allow_null=True)
    kind = serializers.ChoiceField(choices=['rail_line', 'national_road'])
    checked_in = serializers.BooleanField()
    visit_count = serializers.IntegerField()
    last_visited_date = serializers.DateField(allow_null=True)


class TransportFootprintListSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=['rail_line', 'national_road'])
    count = serializers.IntegerField()
    results = TransportFootprintSerializer(many=True)


class RegionRefSerializer(serializers.Serializer):
    adcode = serializers.CharField()
    name = serializers.CharField()


class TopProvinceSerializer(serializers.Serializer):
    adcode = serializers.CharField()
    name = serializers.CharField()
    visit_days = serializers.IntegerField()
    visit_count = serializers.IntegerField()


class FootprintAnnualReportSerializer(serializers.Serializer):
    year = serializers.IntegerField()
    new_provinces_count = serializers.IntegerField()
    new_cities_count = serializers.IntegerField()
    new_districts_count = serializers.IntegerField()
    new_scenic_count = serializers.IntegerField()
    new_scenic_5a_count = serializers.IntegerField()
    new_scenic_4a_count = serializers.IntegerField()
    new_rail_lines_count = serializers.IntegerField()
    new_national_roads_count = serializers.IntegerField()
    new_provinces = RegionRefSerializer(many=True)
    new_cities = RegionRefSerializer(many=True)
    new_districts = RegionRefSerializer(many=True)
    top_provinces = TopProvinceSerializer(many=True)
    travel_days = serializers.IntegerField()


# ---------------------------------------------------------------------------
# Maps
# ---------------------------------------------------------------------------
class MapPlaceSerializer(serializers.Serializer):
    id = serializers.CharField(allow_blank=True)
    name = serializers.CharField(allow_blank=True)
    display_name = serializers.CharField(allow_null=True)
    lat = serializers.FloatField(help_text='WGS-84 latitude.')
    lon = serializers.FloatField(help_text='WGS-84 longitude.')
    adcode = serializers.CharField(allow_null=True)
    province = serializers.CharField(allow_null=True)
    city = serializers.CharField(allow_null=True)
    district = serializers.CharField(allow_null=True)
    category = serializers.CharField(help_text='One of `scenic`, `food`, `lodging`, `station`, … or `other`.')
    types = serializers.CharField(allow_blank=True)
    provider = serializers.ChoiceField(choices=['amap', 'osm'])


class MapSearchResponseSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=['amap', 'osm'])
    degraded = serializers.BooleanField(help_text='`true` when AMap failed and OpenStreetMap answered instead.')
    message = serializers.CharField(allow_null=True)
    results = MapPlaceSerializer(many=True)


class MapSearchUnavailableSerializer(serializers.Serializer):
    provider = serializers.CharField()
    degraded = serializers.BooleanField()
    message = serializers.CharField()
    results = serializers.ListField(child=serializers.CharField(), allow_empty=True)


class MapReverseResponseSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=['amap', 'osm'])
    degraded = serializers.BooleanField()
    message = serializers.CharField(allow_null=True)
    display_name = serializers.CharField(allow_null=True)
    province = serializers.CharField(allow_null=True)
    city = serializers.CharField(allow_null=True)
    district = serializers.CharField(allow_null=True)
    street = serializers.CharField(allow_null=True)
    adcode = serializers.CharField(allow_null=True)
    lat = serializers.FloatField(help_text='The latitude that was sent, unchanged.')
    lon = serializers.FloatField(help_text='The longitude that was sent, unchanged.')


# ---------------------------------------------------------------------------
# Weather
# ---------------------------------------------------------------------------
class WeatherLiveSerializer(serializers.Serializer):
    weather = serializers.CharField(allow_null=True)
    temperature_c = serializers.IntegerField(allow_null=True)
    wind_direction = serializers.CharField(allow_null=True)
    wind_power = serializers.CharField(allow_null=True)
    humidity_pct = serializers.IntegerField(allow_null=True)


class WeatherForecastSerializer(serializers.Serializer):
    date = serializers.CharField(allow_null=True)
    week = serializers.CharField(allow_null=True)
    day_weather = serializers.CharField(allow_null=True)
    night_weather = serializers.CharField(allow_null=True)
    high_c = serializers.IntegerField(allow_null=True)
    low_c = serializers.IntegerField(allow_null=True)
    day_wind = serializers.CharField(allow_null=True)


class WeatherResponseSerializer(serializers.Serializer):
    provider = serializers.CharField()
    resolved_adcode = serializers.CharField(allow_null=True)
    city = serializers.CharField(allow_null=True)
    fallback_used = serializers.BooleanField(
        help_text='`true` when the requested district had no data and a parent city answered.',
    )
    stale = serializers.BooleanField(help_text='`true` when the upstream failed and cached data was served.')
    updated_at = serializers.DateTimeField()
    live = WeatherLiveSerializer(allow_null=True)
    forecasts = WeatherForecastSerializer(many=True)


class PackingTemplateSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    category = serializers.CharField()
    items = serializers.ListField(child=serializers.CharField())


class PackingTemplateListSerializer(serializers.Serializer):
    templates = PackingTemplateSerializer(many=True)


# ---------------------------------------------------------------------------
# Trip extensions
# ---------------------------------------------------------------------------
class TripExtensionFieldsSerializer(serializers.Serializer):
    """Every field the three extension kinds can carry.

    A response holds only the fields of the ``kind`` in the path; the rest are absent.
    """

    # transportation
    transport_mode = serializers.CharField(required=False, allow_null=True)
    terminal_or_waiting_area = serializers.CharField(required=False, allow_null=True)
    gate = serializers.CharField(required=False, allow_null=True)
    seat = serializers.CharField(required=False, allow_null=True)
    boarding_time = serializers.DateTimeField(required=False, allow_null=True)
    highway_or_distance_note = serializers.CharField(required=False, allow_null=True)
    booking_note = serializers.CharField(required=False, allow_null=True)
    # lodging
    room_type = serializers.CharField(required=False, allow_null=True)
    phone = serializers.CharField(required=False, allow_null=True)
    nearby_transit = serializers.CharField(required=False, allow_null=True)
    booking_channel_note = serializers.CharField(required=False, allow_null=True)
    # location
    reservation_required = serializers.BooleanField(required=False, allow_null=True)
    reservation_platform = serializers.CharField(required=False, allow_null=True)
    reservation_time = serializers.DateTimeField(required=False, allow_null=True)
    opening_hours = serializers.CharField(required=False, allow_null=True)
    ticket_price_note = serializers.CharField(required=False, allow_null=True)


class TripExtensionDetailSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text='The id of the trip record this extension belongs to.')
    china_ext = TripExtensionFieldsSerializer()


class CollectionTripExtensionsSerializer(serializers.Serializer):
    transportation = serializers.DictField(child=TripExtensionDetailSerializer())
    lodging = serializers.DictField(child=TripExtensionDetailSerializer())
    location = serializers.DictField(child=TripExtensionDetailSerializer())


class TripExtensionBatchRowSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    china_ext = TripExtensionFieldsSerializer()


class TripExtensionBatchSerializer(serializers.Serializer):
    trip_id = serializers.UUIDField()
    results = TripExtensionBatchRowSerializer(many=True)


class TripExtensionWriteSerializer(serializers.Serializer):
    """Either the extension fields themselves, or ``{"china_ext": {...}}``."""

    china_ext = TripExtensionFieldsSerializer(required=False)

    class Meta:
        ref_name = 'ChinaTripExtensionWrite'


__all__ = [
    'CHINA_TAG',
    'BudgetCategoryRowSerializer',
    'BudgetSummarySerializer',
    'ChinaDetailErrorSerializer',
    'FootprintAnnualReportSerializer',
    'FootprintCheckInSerializer',
    'FootprintSummarySerializer',
    'HomeDashboardSerializer',
    'LocationExtensionSerializer',
    'LodgingExtensionSerializer',
    'MapPlaceSerializer',
    'MapReverseResponseSerializer',
    'MapSearchResponseSerializer',
    'MapSearchUnavailableSerializer',
    'NextTripSerializer',
    'PackingTemplateListSerializer',
    'RegionRefSerializer',
    'ScenicFootprintListSerializer',
    'ScheduleItemSerializer',
    'TopProvinceSerializer',
    'TransportFootprintListSerializer',
    'TransportationExtensionSerializer',
    'TripBudgetPayloadSerializer',
    'TripBudgetSerializer',
    'TripExpenseListSerializer',
    'TripExpenseSerializer',
    'CollectionTripExtensionsSerializer',
    'TripExtensionBatchSerializer',
    'TripExtensionDetailSerializer',
    'TripExtensionWriteSerializer',
    'WeatherResponseSerializer',
]
