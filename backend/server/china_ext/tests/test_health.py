from unittest.mock import patch

from django.test import SimpleTestCase


class ChinaHealthTests(SimpleTestCase):
    @patch('china_ext.views._postgis_ready', return_value=True)
    def test_health_reports_postgis_ready(self, postgis_ready):
        response = self.client.get('/api/china/health/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'status': 'ok',
            'edition': 'china',
            'postgis_ready': True,
        })
        postgis_ready.assert_called_once_with()

    @patch('china_ext.views._postgis_ready', return_value=False)
    def test_health_degrades_without_exposing_errors(self, postgis_ready):
        response = self.client.get('/api/china/health/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'status': 'ok',
            'edition': 'china',
            'postgis_ready': False,
        })
        postgis_ready.assert_called_once_with()
