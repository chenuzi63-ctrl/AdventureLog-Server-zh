import json
from datetime import date, datetime, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from adventures.models import Location, Visit
from users.models import CustomUser

from china_ext.footprints.models import FootprintCheckIn
from china_ext.regions.models import ChinaRegion
from china_ext.regions.services import match_region_by_point, match_regions_by_point
from china_ext.scenic.models import ScenicSpot
from china_ext.scenic.services import suggest_scenic_by_point

SUMMARY_URL = '/api/china/footprints/summary/'
SCENIC_URL = '/api/china/footprints/scenic/'
TRANSPORT_URL = '/api/china/footprints/transport/'
CHECK_IN_URL = '/api/china/footprints/check-in/'
ANNUAL_URL = '/api/china/footprints/annual-report/'
DASHBOARD_URL = '/api/china/home-dashboard/'


def square(xmin, ymin, xmax, ymax):
    polygon = Polygon((
        (xmin, ymin), (xmax, ymin), (xmax, ymax),
        (xmin, ymax), (xmin, ymin),
    ), srid=4326)
    return MultiPolygon(polygon, srid=4326)


def region(adcode, name, level, lon=104.5, lat=25.5, parent=None, geom=None):
    return ChinaRegion.objects.create(
        adcode=adcode,
        name=name,
        level=level,
        parent_adcode=parent,
        center=Point(lon, lat, srid=4326),
        geom=geom,
    )


def scenic(code, name, level, lon, lat, province='510000'):
    return ScenicSpot.objects.create(
        code=code,
        name=name,
        level=level,
        province_adcode=province,
        city_adcode='510100',
        region_text='测试地区',
        location=Point(lon, lat, srid=4326),
    )


class FootprintSpatialTests(TestCase):
    def setUp(self):
        self.province = region(
            '510000', '四川省', 'province', geom=square(100, 20, 110, 30),
        )
        self.city = region(
            '510100', '成都市', 'city', parent='510000', geom=square(103, 24, 106, 27),
        )
        self.district = region(
            '510107', '武侯区', 'district', parent='510100', geom=square(104, 25, 105, 26),
        )

    def test_st_contains_matches_province_city_and_district(self):
        matched = match_regions_by_point(104.5, 25.5)
        self.assertEqual(matched['province'].adcode, '510000')
        self.assertEqual(matched['city'].adcode, '510100')
        self.assertEqual(matched['district'].adcode, '510107')
        self.assertEqual(match_region_by_point(104.5, 25.5).adcode, '510107')

    def test_st_contains_returns_none_outside_available_polygons(self):
        matched = match_regions_by_point(120, 40)
        self.assertIsNone(matched['province'])
        self.assertIsNone(matched['city'])
        self.assertIsNone(matched['district'])

    def test_missing_polygons_fall_back_to_nearest_center_at_same_level(self):
        ChinaRegion.objects.all().update(geom=None)
        region('510800', '广元市', 'city', lon=105.8, lat=32.4, parent='510000')
        matched = match_region_by_point(104.4, 25.4, level='city')
        self.assertEqual(matched.adcode, '510100')

    def test_st_dwithin_uses_two_kilometres_not_two_degrees(self):
        near = scenic('NEAR', '近处景区', '5A', 104.01, 30)
        scenic('FAR', '远处景区', '4A', 104.03, 30)
        candidates = suggest_scenic_by_point(104, 30, radius_m=2000)
        self.assertEqual(list(candidates), [near])
        self.assertGreater(candidates[0].distance_m, 900)
        self.assertLess(candidates[0].distance_m, 1100)
        self.assertIn('ST_DWithin', str(candidates.query))

    def test_invalid_coordinates_and_radius_are_rejected(self):
        with self.assertRaises(ValueError):
            match_region_by_point(200, 30)
        with self.assertRaises(ValueError):
            suggest_scenic_by_point(104, 30, radius_m=0)


@override_settings(DISABLE_BACKGROUND_GEOCODE=True)
class FootprintApiTests(APITestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='footprint-owner', email='footprint-owner@example.com',
            password='test-password-123',
        )
        self.other = CustomUser.objects.create_user(
            username='footprint-other', email='footprint-other@example.com',
            password='test-password-123',
        )
        self.province = region('510000', '四川省', 'province')
        self.province2 = region('510002', '测试省份乙', 'province', lon=105, lat=26)
        self.city = region('510100', '成都市', 'city', parent='510000')
        self.district = region('510107', '武侯区', 'district', parent='510100')
        self.spot5a = scenic('SC5A', '测试五A景区', '5A', 104.05, 30.64)
        self.spot4a = scenic('SC4A', '测试四A景区', '4A', 104.06, 30.65)
        self.client.force_authenticate(self.user)

    def make_checkin(self, target, visited='2026-01-02', **overrides):
        payload = {
            'kind': 'region',
            'target_code': target.adcode,
            'visited_date': visited,
            'note': '年度测试',
        }
        payload.update(overrides)
        return self.client.post(CHECK_IN_URL, payload, format='json')

    def test_check_in_is_idempotent_and_lit_counts_deduplicate_visits(self):
        first = self.make_checkin(self.province)
        self.assertEqual(first.status_code, 201, first.content)
        repeated = self.make_checkin(self.province)
        self.assertEqual(repeated.status_code, 200, repeated.content)
        self.assertEqual(first.json()['id'], repeated.json()['id'])
        second_visit = self.make_checkin(self.province, visited='2026-01-03')
        self.assertEqual(second_visit.status_code, 201, second_visit.content)

        summary = self.client.get(SUMMARY_URL).json()
        self.assertEqual(summary['provinces_count'], 1)
        self.assertEqual(summary['provinces_total'], 34)
        self.assertEqual(summary['province_adcodes'], ['510000'])
        self.assertEqual(FootprintCheckIn.objects.filter(user=self.user).count(), 2)

    def test_scenic_and_transport_filters_include_live_checkin_state(self):
        self.client.post(CHECK_IN_URL, {
            'kind': 'scenic', 'target_code': 'SC5A', 'visited_date': '2026-01-02',
        }, format='json')
        self.client.post(CHECK_IN_URL, {
            'kind': 'scenic', 'target_code': 'SC5A', 'visited_date': '2026-01-03',
        }, format='json')
        self.client.post(CHECK_IN_URL, {
            'kind': 'rail_line', 'target_code': 'HSR_JINGHU', 'visited_date': '2026-01-03',
        }, format='json')

        response = self.client.get(
            SCENIC_URL, {'level': '5A', 'province': '510000', 'checked_in': 'true'},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['count'], 1)
        row = response.json()['results'][0]
        self.assertEqual(row['code'], 'SC5A')
        self.assertTrue(row['checked_in'])
        self.assertEqual(row['visit_count'], 2)
        self.assertEqual(row['last_visited_date'], '2026-01-03')

        unchecked = self.client.get(SCENIC_URL, {'level': '4A', 'checked_in': 'false'})
        self.assertEqual(unchecked.json()['results'][0]['code'], 'SC4A')
        rail = self.client.get(TRANSPORT_URL, {'kind': 'rail_line'})
        jinghu = next(
            row for row in rail.json()['results'] if row['code'] == 'HSR_JINGHU'
        )
        self.assertTrue(jinghu['checked_in'])
        self.assertEqual(jinghu['visit_count'], 1)
        self.assertEqual(self.client.get(SUMMARY_URL).json()['rail_lines_count'], 1)

    def test_cancel_checkin_immediately_reverts_summary(self):
        created = self.make_checkin(self.province).json()
        other = self.make_checkin(self.province2).json()
        self.assertEqual(self.client.get(SUMMARY_URL).json()['provinces_count'], 2)
        response = self.client.delete(f'{CHECK_IN_URL}{created["id"]}/')
        self.assertEqual(response.status_code, 204, response.content)
        self.assertEqual(self.client.get(SUMMARY_URL).json()['provinces_count'], 1)
        self.assertEqual(
            self.client.get(SUMMARY_URL).json()['province_adcodes'], ['510002'],
        )
        self.assertEqual(self.client.delete(f'{CHECK_IN_URL}{created["id"]}/').status_code, 404)
        self.assertTrue(FootprintCheckIn.objects.filter(pk=other['id']).exists())

    def test_annual_report_counts_first_visit_and_estimates_distinct_travel_days(self):
        self.make_checkin(self.province, visited='2025-01-01')
        self.make_checkin(self.province, visited='2026-01-02')
        self.make_checkin(self.province, visited='2026-01-03')
        self.make_checkin(self.province2, visited='2026-01-02')
        self.make_checkin(self.city, visited='2026-01-02')
        self.client.post(CHECK_IN_URL, {
            'kind': 'scenic', 'target_code': 'SC5A', 'visited_date': '2026-01-02',
            'note': '不应进入年度报告的精确备注',
        }, format='json')
        self.client.post(CHECK_IN_URL, {
            'kind': 'rail_line', 'target_code': 'HSR_JINGHU', 'visited_date': '2026-01-02',
        }, format='json')

        response = self.client.get(ANNUAL_URL, {'year': '2026'})
        self.assertEqual(response.status_code, 200, response.content)
        report = response.json()
        self.assertEqual(report['new_provinces_count'], 1)
        self.assertEqual(report['new_cities_count'], 1)
        self.assertEqual(report['new_districts_count'], 0)
        self.assertEqual(report['new_scenic_5a_count'], 1)
        self.assertEqual(report['new_rail_lines_count'], 1)
        self.assertEqual(report['travel_days'], 2)
        self.assertEqual(report['top_provinces'][0]['adcode'], '510000')
        self.assertEqual(report['top_provinces'][0]['visit_days'], 2)
        self.assertNotIn('note', json.dumps(report))
        self.assertNotIn('精确备注', json.dumps(report))

    def test_user_data_is_isolated_for_summary_lists_and_delete(self):
        other_checkin = FootprintCheckIn.objects.create(
            user=self.other, kind='region', target_code='510000', source='manual',
            visited_date=date(2026, 1, 2), note='其他用户私密备注',
        )
        FootprintCheckIn.objects.create(
            user=self.other, kind='scenic', target_code='SC5A', source='manual',
            visited_date=date(2026, 1, 2),
        )
        summary = self.client.get(SUMMARY_URL)
        self.assertEqual(summary.json()['provinces_count'], 0)
        scenic_response = self.client.get(SCENIC_URL, {'checked_in': 'true'})
        self.assertEqual(scenic_response.json()['count'], 0)
        self.assertEqual(
            self.client.delete(f'{CHECK_IN_URL}{other_checkin.id}/').status_code, 404,
        )
        self.assertTrue(FootprintCheckIn.objects.filter(pk=other_checkin.id).exists())

    def test_location_association_and_target_catalog_are_validated(self):
        other_location = Location.objects.create(user=self.other, name='他人地点')
        response = self.make_checkin(
            self.province, location_id=str(other_location.id),
        )
        self.assertEqual(response.status_code, 400)
        unknown = self.make_checkin(self.province, target_code='UNKNOWN')
        self.assertEqual(unknown.status_code, 400)
        self.assertEqual(FootprintCheckIn.objects.count(), 0)

    def test_home_dashboard_uses_real_f3_counts_and_remains_user_scoped(self):
        FootprintCheckIn.objects.create(
            user=self.other, kind='region', target_code='510002', source='manual',
            visited_date=date(2026, 1, 2),
        )
        self.make_checkin(self.province)
        self.make_checkin(self.city)
        self.make_checkin(self.district)
        self.client.post(CHECK_IN_URL, {
            'kind': 'scenic', 'target_code': 'SC5A', 'visited_date': '2026-01-02',
        }, format='json')
        summary_response = self.client.get(SUMMARY_URL)
        self.assertEqual(summary_response.status_code, 200, summary_response.content)
        response = self.client.get(DASHBOARD_URL)
        self.assertEqual(response.status_code, 200, response.content)
        dashboard_summary = response.json()['footprint_summary']
        self.assertEqual(dashboard_summary, summary_response.json())
        self.assertEqual(dashboard_summary['districts_count'], 1)

    def test_home_dashboard_matches_summary_for_district_only_checkin(self):
        FootprintCheckIn.objects.create(
            user=self.other, kind='region', target_code='510002', source='manual',
            visited_date=date(2026, 1, 2),
        )
        self.make_checkin(self.district)
        summary_response = self.client.get(SUMMARY_URL)
        self.assertEqual(summary_response.status_code, 200, summary_response.content)
        dashboard_response = self.client.get(DASHBOARD_URL)
        self.assertEqual(dashboard_response.status_code, 200, dashboard_response.content)
        expected = {
            'provinces_count': 0,
            'provinces_total': 34,
            'cities_count': 0,
            'districts_count': 1,
            'scenic_5a_count': 0,
            'scenic_4a_count': 0,
            'rail_lines_count': 0,
            'national_roads_count': 0,
            'province_adcodes': [],
        }
        summary = summary_response.json()
        dashboard_summary = dashboard_response.json()['footprint_summary']
        self.assertEqual(summary, expected)
        self.assertEqual(dashboard_summary, summary)
        for legacy_key in ('visited_provinces', 'visited_cities', 'visited_locations'):
            self.assertNotIn(legacy_key, dashboard_summary)

    def test_home_dashboard_matches_summary_for_region_hierarchy_without_scenic(self):
        self.make_checkin(self.province)
        self.make_checkin(self.city)
        self.make_checkin(self.district)
        summary_response = self.client.get(SUMMARY_URL)
        self.assertEqual(summary_response.status_code, 200, summary_response.content)
        dashboard_response = self.client.get(DASHBOARD_URL)
        self.assertEqual(dashboard_response.status_code, 200, dashboard_response.content)
        expected = {
            'provinces_count': 1,
            'provinces_total': 34,
            'cities_count': 1,
            'districts_count': 1,
            'scenic_5a_count': 0,
            'scenic_4a_count': 0,
            'rail_lines_count': 0,
            'national_roads_count': 0,
            'province_adcodes': ['510000'],
        }
        summary = summary_response.json()
        dashboard_summary = dashboard_response.json()['footprint_summary']
        self.assertEqual(summary, expected)
        self.assertEqual(dashboard_summary, summary)
        for legacy_key in ('visited_provinces', 'visited_cities', 'visited_locations'):
            self.assertNotIn(legacy_key, dashboard_summary)

    def test_all_footprint_endpoints_require_authentication(self):
        self.client.force_authenticate(None)
        for url in (SUMMARY_URL, SCENIC_URL, TRANSPORT_URL, ANNUAL_URL):
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (401, 403))
        self.assertIn(self.client.post(CHECK_IN_URL, {}, format='json').status_code, (401, 403))


@override_settings(DISABLE_BACKGROUND_GEOCODE=True)
class FootprintBackfillTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='backfill-owner', email='backfill-owner@example.com',
            password='test-password-123',
        )
        region('510000', '四川省', 'province', geom=square(100, 20, 110, 30))
        region('510100', '成都市', 'city', parent='510000', geom=square(103, 24, 106, 27))
        region('510107', '武侯区', 'district', parent='510100', geom=square(104, 25, 105, 26))

    def test_backfill_is_idempotent_and_uses_visit_date(self):
        location = Location.objects.create(
            user=self.user, name='历史地点', coordinates=Point(104.5, 25.5, srid=4326),
        )
        Visit.objects.create(
            location=location,
            start_date=datetime(2024, 5, 1, 16, 30, tzinfo=timezone.utc),
        )
        output = StringIO()
        call_command('backfill_china_footprints', stdout=output)
        self.assertEqual(FootprintCheckIn.objects.filter(location=location).count(), 3)
        self.assertEqual(
            set(FootprintCheckIn.objects.filter(location=location).values_list(
                'visited_date', flat=True,
            )),
            {date(2024, 5, 2)},
        )
        call_command('backfill_china_footprints', stdout=output)
        self.assertEqual(FootprintCheckIn.objects.filter(location=location).count(), 3)
        self.assertTrue(all(
            row.source == 'auto' for row in FootprintCheckIn.objects.filter(location=location)
        ))


class ChinaStaticDataImportTests(TestCase):
    def test_core_seed_import_is_idempotent(self):
        scenic_path = Path(__file__).resolve().parents[1] / 'data' / 'scenic_spots.json'
        with scenic_path.open(encoding='utf-8') as source:
            expected_spots = len(json.load(source)['scenic_spots'])

        call_command('import_china_static_data', stdout=StringIO())
        regions = ChinaRegion.objects.count()
        spots = ScenicSpot.objects.count()
        imported_codes = set(ScenicSpot.objects.values_list('code', flat=True))
        self.assertEqual(
            ChinaRegion.objects.filter(level='province').count(), 34,
        )
        self.assertEqual(spots, expected_spots)
        self.assertGreaterEqual(ScenicSpot.objects.filter(level='5A').count(), 150)
        self.assertEqual(
            ScenicSpot.objects.filter(level='5A').values('province_adcode')
            .distinct().count(),
            31,
        )
        call_command('import_china_static_data', stdout=StringIO())
        self.assertEqual(ChinaRegion.objects.count(), regions)
        self.assertEqual(ScenicSpot.objects.count(), spots)
        self.assertEqual(
            set(ScenicSpot.objects.values_list('code', flat=True)), imported_codes,
        )

    def test_geojson_replacement_updates_polygon_by_adcode(self):
        feature = {
            'type': 'FeatureCollection',
            'features': [{
                'type': 'Feature',
                'properties': {
                    'adcode': '999000', 'name': '导入测试省', 'level': 'province',
                    'center': [104, 30],
                },
                'geometry': json.loads(square(100, 20, 110, 30).json),
            }],
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'regions.geojson'
            path.write_text(json.dumps(feature), encoding='utf-8')
            call_command(
                'import_china_static_data', regions_geojson=path, stdout=StringIO(),
            )
            call_command(
                'import_china_static_data', regions_geojson=path, stdout=StringIO(),
            )
        imported = ChinaRegion.objects.get(adcode='999000')
        self.assertEqual(imported.name, '导入测试省')
        self.assertEqual(imported.geom.geom_type, 'MultiPolygon')
        self.assertEqual(ChinaRegion.objects.filter(adcode='999000').count(), 1)
