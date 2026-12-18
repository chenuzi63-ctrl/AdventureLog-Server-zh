import os
from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase

from users.models import CustomUser
from .mocks import json_response


def live(adcode='530400', city='玉溪市'):
    return {
        'adcode': adcode, 'city': city, 'weather': '多云', 'temperature': '16',
        'winddirection': '东南', 'windpower': '≤3', 'humidity': '52',
    }


def forecast(adcode='530400', city='玉溪市'):
    return {
        'adcode': adcode, 'city': city,
        'casts': [{
            'date': '2026-12-18', 'week': '5', 'dayweather': '晴', 'nightweather': '多云',
            'daytemp': '20', 'nighttemp': '7', 'daywind': '南', 'daypower': '≤3',
        }],
    }


class WeatherApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = CustomUser.objects.create_user(
            username='weather-owner', email='weather-owner@example.com', password='test-password-123'
        )
        self.client.force_authenticate(self.user)

    @patch('china_ext.utils.http.requests.get')
    def test_district_falls_back_to_parent_city_and_second_request_hits_both_caches(self, get):
        def route(*args, **kwargs):
            params = kwargs['params']
            identifier, extensions = params['city'], params['extensions']
            if identifier == '530402':
                return json_response({'status': '1', 'lives': [], 'forecasts': []})
            if extensions == 'base':
                return json_response({'status': '1', 'lives': [live()]})
            return json_response({'status': '1', 'forecasts': [forecast()]})

        get.side_effect = route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            first = self.client.get('/api/china/weather/', {'adcode': '530402', 'city': '玉溪市'})
            second = self.client.get('/api/china/weather/', {'adcode': '530402', 'city': '玉溪市'})

        self.assertEqual(first.status_code, 200, first.content)
        payload = first.json()
        self.assertEqual(payload['resolved_adcode'], '530400')
        self.assertTrue(payload['fallback_used'])
        self.assertEqual(payload['city'], '玉溪市')
        self.assertEqual(payload['live'], {
            'weather': '多云', 'temperature_c': 16, 'wind_direction': '东南',
            'wind_power': '≤3', 'humidity_pct': 52,
        })
        self.assertEqual(payload['forecasts'][0]['week'], '周五')
        self.assertEqual(payload['forecasts'][0]['high_c'], 20)
        self.assertEqual(payload['forecasts'][0]['low_c'], 7)
        self.assertEqual(payload['forecasts'][0]['day_wind'], '南风 ≤3级')
        self.assertTrue(payload['updated_at'].endswith('+08:00'))
        self.assertEqual(get.call_count, 4)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(get.call_count, 4, 'cached live and forecast must not trigger more HTTP calls')

    @patch('china_ext.utils.http.requests.get')
    def test_cache_uses_thirty_minute_and_three_hour_ttls(self, get):
        def route(*args, **kwargs):
            if kwargs['params']['extensions'] == 'base':
                return json_response({'status': '1', 'lives': [live()]})
            return json_response({'status': '1', 'forecasts': [forecast()]})

        get.side_effect = route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            with patch('china_ext.weather.services.cache.set', wraps=cache.set) as cache_set:
                response = self.client.get('/api/china/weather/', {'adcode': '530400'})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['fallback_used'])
        self.assertEqual([call.args[2] for call in cache_set.call_args_list], [1800, 10800])

    @patch('china_ext.utils.http.requests.get')
    def test_empty_district_and_parent_fall_back_to_city_name(self, get):
        def route(*args, **kwargs):
            params = kwargs['params']
            identifier, extensions = params['city'], params['extensions']
            if identifier in ('530402', '530400'):
                return json_response({'status': '1', 'lives': [], 'forecasts': []})
            self.assertEqual(identifier, '玉溪市')
            if extensions == 'base':
                return json_response({'status': '1', 'lives': [live()]})
            return json_response({'status': '1', 'forecasts': [forecast()]})

        get.side_effect = route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            response = self.client.get('/api/china/weather/', {'adcode': '530402', 'city': '玉溪市'})

        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['fallback_used'])
        self.assertEqual(response.json()['resolved_adcode'], '530400')
        self.assertEqual(get.call_count, 6)

    @patch('china_ext.utils.http.requests.get')
    def test_no_weather_in_any_candidate_returns_404(self, get):
        get.return_value = json_response({'status': '1', 'lives': [], 'forecasts': []})
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            response = self.client.get('/api/china/weather/', {'adcode': '530400'})

        self.assertEqual(response.status_code, 404)
        self.assertEqual(get.call_count, 2)

    @patch('china_ext.utils.http.requests.get')
    def test_missing_key_returns_sanitized_503_without_network_call(self, get):
        with patch.dict(os.environ, {'AMAP_API_KEY': ''}):
            response = self.client.get('/api/china/weather/', {'adcode': '530400'})

        self.assertEqual(response.status_code, 503)
        self.assertNotIn('AMAP_API_KEY', response.content.decode())
        get.assert_not_called()

    def test_packing_templates_return_validated_static_asset(self):
        response = self.client.get('/api/china/packing-templates/')

        self.assertEqual(response.status_code, 200)
        templates = response.json()['templates']
        self.assertEqual(len(templates), 6)
        self.assertEqual(templates[0]['id'], 'tpl_docs')
        self.assertIn('身份证', templates[0]['items'])
        self.assertNotIn('meta', response.json())

    def test_invalid_or_missing_location_and_anonymous_requests_are_rejected(self):
        self.assertEqual(self.client.get('/api/china/weather/').status_code, 400)
        self.assertEqual(self.client.get('/api/china/weather/', {'adcode': 'ABC'}).status_code, 400)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get('/api/china/weather/', {'adcode': '530400'}).status_code, 401)
        self.assertEqual(self.client.get('/api/china/packing-templates/').status_code, 401)
