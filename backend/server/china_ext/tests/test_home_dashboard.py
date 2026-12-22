from datetime import datetime, time, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from rest_framework.test import APITestCase

from adventures.models import (
    Checklist, ChecklistItem, Collection, Location, Lodging, Transportation,
)
from users.models import CustomUser

from china_ext.budgets.models import TripBudget, TripExpense
from china_ext.trip_ext.models import LocationExtension

SHANGHAI = ZoneInfo('Asia/Shanghai')
DASHBOARD_URL = '/api/china/home-dashboard/'


class HomeDashboardApiTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(
            username='home-owner', email='home-owner@example.com', password='test-password-123',
        )
        self.other = CustomUser.objects.create_user(
            username='home-other', email='home-other@example.com', password='test-password-123',
        )
        self.today = datetime.now(SHANGHAI).date()
        self.client.force_authenticate(self.owner)

    def make_trip(self, user=None, name='川西环线', start_offset=-1, end_offset=2):
        return Collection.objects.create(
            user=user or self.owner,
            name=name,
            type='trip',
            start_date=self.today + timedelta(days=start_offset),
            end_date=self.today + timedelta(days=end_offset),
        )

    def populate_active_trip(self):
        trip = self.make_trip()
        location = Location.objects.create(user=self.owner, name='九寨沟', location='四川阿坝')
        location.collections.add(trip)

        checklist = Checklist.objects.create(user=self.owner, collection=trip, name='出发前')
        ChecklistItem.objects.create(
            user=self.owner, checklist=checklist, name='身份证', is_checked=True,
        )
        ChecklistItem.objects.create(
            user=self.owner, checklist=checklist, name='充电器', is_checked=False,
        )
        Transportation.objects.create(
            user=self.owner, collection=trip, type='train', name='成都东至镇江关',
            from_location='成都', to_location='镇江关',
            date=datetime.combine(self.today, time(hour=8), tzinfo=SHANGHAI),
        )
        Lodging.objects.create(
            user=self.owner, collection=trip, name='沟口酒店', location='九寨沟口',
            check_in=datetime.combine(
                self.today + timedelta(days=1), time(hour=15), tzinfo=SHANGHAI,
            ),
        )
        LocationExtension.objects.create(
            location=location,
            reservation_time=datetime.combine(self.today, time(hour=10), tzinfo=SHANGHAI),
        )
        TripBudget.objects.create(trip=trip, total_budget_cents=500000)
        TripExpense.objects.create(
            trip=trip, title='车票', amount_cents=12345,
            category='transport', spent_date=self.today,
        )
        return trip

    def test_active_trip_dashboard_aggregates_all_sections(self):
        trip = self.populate_active_trip()

        response = self.client.get(DASHBOARD_URL)
        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        next_trip = payload['next_trip']
        self.assertEqual(next_trip['trip_id'], str(trip.id))
        self.assertEqual(next_trip['title'], '川西环线')
        self.assertEqual(next_trip['destination'], '四川阿坝')
        self.assertEqual(next_trip['status'], 'active')
        self.assertEqual(next_trip['days_offset'], -1)
        self.assertEqual(next_trip['checklist_done'], 1)
        self.assertEqual(next_trip['checklist_total'], 2)

        schedule = payload['upcoming_schedule']
        self.assertLessEqual(len(schedule), 6)
        self.assertEqual(
            {row['type'] for row in schedule}, {'transport', 'lodging', 'attraction'},
        )
        self.assertTrue(all(row['date'] in {
            self.today.isoformat(), (self.today + timedelta(days=1)).isoformat(),
        } for row in schedule))
        self.assertEqual(payload['budget_summary'], {
            'trip_id': str(trip.id),
            'currency': 'CNY',
            'total_budget_cents': 500000,
            'total_spent_cents': 12345,
            'remaining_cents': 487655,
            'is_over_budget': False,
        })
        self.assertEqual(payload['footprint_summary'], {
            'provinces_count': 0,
            'provinces_total': 34,
            'cities_count': 0,
            'districts_count': 0,
            'scenic_5a_count': 0,
            'scenic_4a_count': 0,
            'rail_lines_count': 0,
            'national_roads_count': 0,
            'province_adcodes': [],
        })
        self.assertTrue(payload['generated_at'].endswith('+08:00'))

    def test_nearest_future_trip_is_selected_when_no_trip_is_active(self):
        self.make_trip(name='较远行程', start_offset=10, end_offset=12)
        nearest = self.make_trip(name='元旦行程', start_offset=3, end_offset=5)

        response = self.client.get(DASHBOARD_URL)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['next_trip']['trip_id'], str(nearest.id))
        self.assertEqual(response.json()['next_trip']['status'], 'upcoming')
        self.assertEqual(response.json()['next_trip']['days_offset'], 3)
        self.assertEqual(response.json()['budget_summary']['trip_id'], str(nearest.id))

    def test_other_users_private_trips_are_not_visible(self):
        self.make_trip(user=self.other, name='他人私密行程', start_offset=-1, end_offset=2)
        owned = self.make_trip(name='我的未来行程', start_offset=4, end_offset=6)

        response = self.client.get(DASHBOARD_URL)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['next_trip']['trip_id'], str(owned.id))
        self.assertEqual(response.json()['next_trip']['title'], '我的未来行程')

    def test_each_module_failure_degrades_independently(self):
        self.populate_active_trip()
        cases = (
            (
                mock.patch(
                    'china_ext.dashboard.views.build_next_trip',
                    side_effect=RuntimeError('test-only module failure'),
                ),
                'next_trip',
                None,
            ),
            (
                mock.patch(
                    'china_ext.dashboard.views.build_upcoming_schedule',
                    side_effect=RuntimeError('test-only module failure'),
                ),
                'upcoming_schedule',
                [],
            ),
            (
                mock.patch(
                    'china_ext.dashboard.views.build_budget_summary',
                    side_effect=RuntimeError('test-only module failure'),
                ),
                'budget_summary',
                None,
            ),
            (
                mock.patch(
                    'china_ext.dashboard.views.build_footprint_summary',
                    side_effect=RuntimeError('test-only module failure'),
                ),
                'footprint_summary',
                None,
            ),
        )
        for patcher, field, fallback in cases:
            with self.subTest(module=field), patcher, self.assertLogs(
                'china_ext.dashboard.views', level='ERROR',
            ):
                response = self.client.get(DASHBOARD_URL)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response.json()[field], fallback)
                self.assertTrue(response.json()['generated_at'].endswith('+08:00'))
                for other_field in ('next_trip', 'upcoming_schedule', 'budget_summary', 'footprint_summary'):
                    if other_field != field:
                        self.assertIsNotNone(response.json()[other_field])

    def test_authentication_is_required(self):
        self.client.force_authenticate(None)
        response = self.client.get(DASHBOARD_URL)
        self.assertIn(response.status_code, (401, 403))
