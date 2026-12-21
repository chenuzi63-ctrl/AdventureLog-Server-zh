"""Deleting a Location must not collide with china footprint unique keys.

The footprint table is unique on (user, kind, target_code, visited_date, location)
with NULL locations treated as equal.  When a location is deleted its rows become
NULL, which used to raise IntegrityError (409) if an identical detached row already
existed.  These tests pin the pre-delete dedupe in both directions.
"""

from datetime import date

from django.contrib.gis.geos import Point
from django.test import override_settings
from rest_framework.test import APITestCase

from adventures.models import Location
from china_ext.footprints.models import FootprintCheckIn
from china_ext.regions.models import ChinaRegion
from users.models import CustomUser


@override_settings(DISABLE_BACKGROUND_GEOCODE=True)
class LocationDeleteFootprintConflictTests(APITestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='location-owner', email='location-owner@example.com',
            password='test-password-123',
        )
        self.client.force_authenticate(self.user)
        ChinaRegion.objects.create(
            adcode='510000', name='四川省', level='province',
            center=Point(104.5, 25.5, srid=4326),
        )
        self.first = Location.objects.create(
            user=self.user, name='成都一店', coordinates=Point(104.06, 30.67, srid=4326),
        )
        self.second = Location.objects.create(
            user=self.user, name='成都二店', coordinates=Point(104.07, 30.68, srid=4326),
        )

    def _checkin(self, location, visited=date(2026, 1, 2)):
        return FootprintCheckIn.objects.create(
            user=self.user,
            kind=FootprintCheckIn.Kind.REGION,
            target_code='510000',
            source=FootprintCheckIn.Source.AUTO,
            visited_date=visited,
            location=location,
        )

    def test_two_locations_same_province_delete_sequentially(self):
        self._checkin(self.first)
        self._checkin(self.second)

        first_response = self.client.delete(f'/api/locations/{self.first.id}/')
        second_response = self.client.delete(f'/api/locations/{self.second.id}/')

        self.assertEqual(first_response.status_code, 204, first_response.content)
        self.assertEqual(second_response.status_code, 204, second_response.content)
        remaining = FootprintCheckIn.objects.filter(user=self.user)
        self.assertEqual(remaining.count(), 1)
        self.assertIsNone(remaining.first().location_id)

    def test_detached_footprint_then_delete_linked_location(self):
        self._checkin(None)
        self._checkin(self.first)

        response = self.client.delete(f'/api/locations/{self.first.id}/')

        self.assertEqual(response.status_code, 204, response.content)
        remaining = FootprintCheckIn.objects.filter(user=self.user)
        self.assertEqual(remaining.count(), 1)
        self.assertIsNone(remaining.first().location_id)

    def test_unrelated_footprints_survive_location_delete(self):
        self._checkin(self.first, visited=date(2026, 1, 2))
        self._checkin(self.first, visited=date(2026, 1, 3))
        self._checkin(self.second, visited=date(2026, 1, 2))

        response = self.client.delete(f'/api/locations/{self.first.id}/')

        self.assertEqual(response.status_code, 204, response.content)
        remaining = FootprintCheckIn.objects.filter(user=self.user)
        # 两个日期互不相同，删除 first 后它的两条都变为 NULL，与 second 的那条不冲突。
        self.assertEqual(remaining.count(), 3)
        self.assertEqual(remaining.filter(location__isnull=True).count(), 2)
        self.assertEqual(remaining.filter(location=self.second).count(), 1)
