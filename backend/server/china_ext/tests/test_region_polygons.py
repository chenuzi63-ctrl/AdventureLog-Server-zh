import json
from io import StringIO
from pathlib import Path

from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from china_ext.data.validate_static_data import PROVINCE_ADCODES, validate_region_polygons
from china_ext.regions.models import ChinaRegion
from china_ext.regions.services import match_region_by_point
from china_ext.scenic.models import ScenicSpot

DATA_DIR = Path(__file__).resolve().parents[1] / 'data'
GEOJSON_PATH = DATA_DIR / 'china_regions.geojson'


class ProvincePolygonDataTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with GEOJSON_PATH.open(encoding='utf-8') as source:
            cls.payload = json.load(source)

    def test_static_validator_requires_and_finds_all_34_provinces(self):
        errors = []

        count = validate_region_polygons(self.payload, errors)

        self.assertEqual(errors, [])
        self.assertEqual(count, 34)
        self.assertEqual(len(self.payload['features']), 34)
        self.assertEqual(
            {feature['properties']['adcode'] for feature in self.payload['features']},
            PROVINCE_ADCODES,
        )

    def test_every_polygon_has_valid_geos_topology(self):
        for feature in self.payload['features']:
            adcode = feature['properties']['adcode']
            with self.subTest(adcode=adcode):
                geom = GEOSGeometry(json.dumps(feature['geometry']), srid=4326)
                self.assertFalse(geom.empty)
                self.assertTrue(geom.valid, geom.valid_reason)
                self.assertIn(geom.geom_type, ('Polygon', 'MultiPolygon'))
                self.assertEqual(geom.srid, 4326)


class ProvincePolygonSpatialTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        output = StringIO()
        call_command('import_china_static_data', stdout=output)
        cls.first_import_output = output.getvalue()

    def test_full_import_is_idempotent_and_preserves_existing_catalogues(self):
        second_output = StringIO()

        call_command('import_china_static_data', stdout=second_output)

        expected_summary = '景区 361，多边形 34，高铁 39，国道 27'
        self.assertIn(expected_summary, self.first_import_output)
        self.assertIn(expected_summary, second_output.getvalue())
        self.assertEqual(
            ChinaRegion.objects.filter(level='province', geom__isnull=False).count(), 34,
        )
        self.assertEqual(ChinaRegion.objects.count(), 40)
        self.assertEqual(ScenicSpot.objects.count(), 361)

    def test_forbidden_city_wgs84_point_matches_beijing(self):
        matched = match_region_by_point(116.397026, 39.916345, level='province')

        self.assertIsNotNone(matched)
        self.assertEqual(matched.adcode, '110000')

    def test_jinghong_wgs84_point_matches_yunnan(self):
        matched = match_region_by_point(100.797482, 22.007351, level='province')

        self.assertIsNotNone(matched)
        self.assertEqual(matched.adcode, '530000')
