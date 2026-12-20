import copy
import json
from pathlib import Path

from django.test import SimpleTestCase

from china_ext.data.validate_static_data import validate_scenic

DATA_DIR = Path(__file__).resolve().parents[1] / 'data'
ORIGINAL_SEED_CODES = {
    'SC_5A_GUGONG', 'SC_5A_JIUZHAIGOU', 'SC_5A_HUANGSHAN',
    'SC_4A_WUHOUCI', 'SC_4A_DUFU',
}
YUNNAN_SCENIC_NAMES = {
    '昆明市石林风景区',
    '昆明市昆明世博园景区',
    '丽江市丽江古城景区',
    '丽江市玉龙雪山景区',
    '大理州崇圣寺三塔文化旅游区',
    '西双版纳州中科院西双版纳热带植物园',
    '迪庆州普达措国家公园',
    '保山市火山热海旅游区',
    '文山州普者黑旅游景区',
    '腾冲市和顺古镇景区',
}


class ScenicCatalogValidationTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with (DATA_DIR / 'scenic_spots.json').open(encoding='utf-8') as source:
            cls.payload = json.load(source)
        cls.rows = cls.payload['scenic_spots']

    def test_catalog_passes_static_validation(self):
        errors = []
        total, scenic_5a, province_count = validate_scenic(self.payload, errors)

        self.assertEqual(errors, [])
        self.assertEqual(total, len(self.rows))
        self.assertGreaterEqual(scenic_5a, 150)
        self.assertEqual(province_count, 31)

    def test_original_seed_codes_are_preserved(self):
        self.assertTrue(ORIGINAL_SEED_CODES.issubset({row['code'] for row in self.rows}))

    def test_yunnan_catalog_is_complete(self):
        names = {
            row['name'] for row in self.rows
            if row['level'] == '5A' and row['province_adcode'] == '530000'
        }
        self.assertEqual(names, YUNNAN_SCENIC_NAMES)

    def test_validator_rejects_duplicate_codes_and_invalid_coordinates(self):
        payload = copy.deepcopy(self.payload)
        payload['scenic_spots'][0]['code'] = payload['scenic_spots'][1]['code']
        payload['scenic_spots'][0]['lon'] = 0
        errors = []

        validate_scenic(payload, errors)

        self.assertTrue(any('code 重复' in error for error in errors))
        self.assertTrue(any('lon 非法' in error for error in errors))
