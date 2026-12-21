import os
import threading
import time
from unittest.mock import patch

import requests
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from china_ext.maps import services as map_services
from users.models import CustomUser
from .mocks import json_response


class MapApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = CustomUser.objects.create_user(
            username='map-owner', email='map-owner@example.com', password='test-password-123'
        )
        self.client.force_authenticate(self.user)

    @patch('china_ext.utils.http.requests.get')
    def test_amap_search_converts_coordinates_maps_category_and_drops_empty_pois(self, get):
        get.return_value = json_response({
            'status': '1',
            'pois': [
                {
                    'id': 'B000A83M61', 'name': '故宫博物院',
                    'address': '景山前街4号', 'pname': '北京市', 'cityname': '北京市',
                    'adname': '东城区', 'adcode': '110101',
                    'type': '风景名胜;风景名胜;国家级景点', 'location': '116.397155,39.916345',
                },
                {'id': 'NO_COORDINATES', 'name': '无坐标结果', 'location': ''},
            ],
        })
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            response = self.client.get('/api/china/map/search/', {'q': '故宫', 'city': '北京'})

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertEqual((payload['provider'], payload['degraded'], payload['message']), ('amap', False, None))
        self.assertEqual(len(payload['results']), 1)
        result = payload['results'][0]
        self.assertEqual(result['category'], 'scenic')
        self.assertEqual(result['display_name'], '北京市东城区景山前街4号')
        self.assertNotEqual(result['lon'], 116.397155)
        self.assertNotEqual(result['lat'], 39.916345)
        self.assertEqual(result['adcode'], '110101')
        params = get.call_args.kwargs['params']
        self.assertEqual((params['key'], params['page'], params['offset']), ('unit-test-amap-key', 1, 20))

    @patch('china_ext.utils.http.requests.get')
    def test_amap_failure_degrades_to_osm_with_chinese_message(self, get):
        get.side_effect = [
            json_response({'status': '0', 'info': 'DAILY_QUERY_OVER_LIMIT'}),
            json_response([{
                'osm_type': 'node', 'osm_id': 123, 'name': '测试餐馆',
                'display_name': '测试餐馆, 北京市', 'lat': '39.9', 'lon': '116.3',
                'category': 'amenity', 'type': 'restaurant',
                'address': {'state': '北京市', 'city': '北京市', 'city_district': '东城区'},
            }]),
        ]
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            response = self.client.get('/api/china/map/search/', {'q': '餐馆'})

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertEqual(payload['provider'], 'osm')
        self.assertTrue(payload['degraded'])
        self.assertEqual(payload['message'], '高德搜索暂不可用，已自动切换至备用数据源')
        self.assertEqual(payload['results'][0]['lat'], 39.9)
        self.assertEqual(payload['results'][0]['lon'], 116.3)
        self.assertEqual(payload['results'][0]['category'], 'food')

    @patch('china_ext.utils.http.requests.get')
    def test_missing_amap_key_uses_osm_without_calling_amap(self, get):
        get.return_value = json_response([])
        with patch.dict(os.environ, {'AMAP_API_KEY': ''}):
            response = self.client.get('/api/china/map/search/', {'q': '空白结果'})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['degraded'])
        self.assertEqual(response.json()['results'], [])
        self.assertEqual(get.call_count, 1)
        self.assertIn('nominatim.openstreetmap.org/search', get.call_args.args[0])

    @patch('china_ext.utils.http.requests.get')
    def test_reverse_converts_input_to_gcj_for_amap_and_preserves_original_wgs84(self, get):
        get.return_value = json_response({
            'status': '1',
            'regeocode': {
                'formattedAddress': '云南省玉溪市红塔区玉兴路街道',
                'addressComponent': {
                    'province': '云南省', 'city': '玉溪市', 'district': '红塔区',
                    'township': '玉兴路街道', 'adcode': '530402',
                },
            },
        })
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            response = self.client.get('/api/china/map/reverse/', {'lat': 24.35123, 'lon': 102.54891})

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertEqual(payload['provider'], 'amap')
        self.assertFalse(payload['degraded'])
        self.assertEqual(payload['district'], '红塔区')
        self.assertEqual(payload['street'], '玉兴路街道')
        self.assertEqual(payload['adcode'], '530402')
        self.assertEqual((payload['lat'], payload['lon']), (24.35123, 102.54891))
        requested_location = get.call_args.kwargs['params']['location']
        self.assertNotEqual(requested_location, '102.548910000000,24.351230000000')

    @patch('china_ext.utils.http.requests.get')
    def test_reverse_timeout_degrades_to_osm(self, get):
        get.side_effect = [
            requests.Timeout('mock timeout'),
            json_response({
                'display_name': '云南省玉溪市红塔区玉兴路',
                'address': {
                    'state': '云南省', 'city': '玉溪市', 'district': '红塔区', 'road': '玉兴路',
                },
            }),
        ]
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            response = self.client.get('/api/china/map/reverse/', {'lat': 24.35123, 'lon': 102.54891})

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertEqual(payload['provider'], 'osm')
        self.assertTrue(payload['degraded'])
        self.assertEqual(payload['message'], '高德逆地理暂不可用，已自动切换至备用数据源')
        self.assertEqual(payload['street'], '玉兴路')
        self.assertEqual((payload['lat'], payload['lon']), (24.35123, 102.54891))

    @patch('china_ext.utils.http.requests.get')
    def test_reverse_geocode_caches_amap_result_for_seven_days(self, get):
        get.return_value = json_response({
            'status': '1',
            'regeocode': {
                'formattedAddress': '云南省玉溪市红塔区玉兴路街道',
                'addressComponent': {
                    'province': '云南省', 'city': '玉溪市', 'district': '红塔区',
                    'township': '玉兴路街道', 'adcode': '530402',
                },
            },
        })
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            with patch('china_ext.maps.services.cache.set', wraps=cache.set) as cache_set:
                first = self.client.get('/api/china/map/reverse/', {'lat': 24.35123, 'lon': 102.54891})
                second = self.client.get('/api/china/map/reverse/', {'lat': 24.35123, 'lon': 102.54891})
                other = self.client.get('/api/china/map/reverse/', {'lat': 24.36000, 'lon': 102.56000})

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(second.status_code, 200, second.content)
        self.assertEqual(other.status_code, 200, other.content)
        self.assertEqual(get.call_count, 2, 'repeated coordinates reuse the cached address; new ones do not')
        self.assertEqual(first.json()['adcode'], second.json()['adcode'])
        ttl = 7 * 24 * 60 * 60
        self.assertTrue(
            any(call.args[2] == ttl for call in cache_set.call_args_list),
            'reverse geocode result must be cached for 7 days',
        )

    @patch('china_ext.utils.http.requests.get')
    def test_reverse_osm_fallback_is_not_pinned_in_cache(self, get):
        get.side_effect = [
            requests.Timeout('mock timeout'),
            json_response({
                'display_name': '云南省玉溪市红塔区玉兴路',
                'address': {'state': '云南省', 'city': '玉溪市', 'district': '红塔区', 'road': '玉兴路'},
            }),
            json_response({
                'status': '1',
                'regeocode': {
                    'formattedAddress': '云南省玉溪市红塔区玉兴路街道',
                    'addressComponent': {
                        'province': '云南省', 'city': '玉溪市', 'district': '红塔区',
                        'township': '玉兴路街道', 'adcode': '530402',
                    },
                },
            }),
        ]
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            first = self.client.get('/api/china/map/reverse/', {'lat': 24.35123, 'lon': 102.54891})
            second = self.client.get('/api/china/map/reverse/', {'lat': 24.35123, 'lon': 102.54891})

        self.assertEqual(first.json()['provider'], 'osm')
        self.assertTrue(first.json()['degraded'])
        self.assertEqual(second.json()['provider'], 'amap')
        self.assertFalse(second.json()['degraded'])

    @patch('china_ext.utils.http.requests.get')
    def test_both_providers_failing_returns_sanitized_503(self, get):
        get.side_effect = requests.Timeout('mock timeout')
        with patch.dict(os.environ, {'AMAP_API_KEY': 'never-expose-this-test-key'}):
            response = self.client.get('/api/china/map/search/', {'q': '故宫'})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['results'], [])
        self.assertNotIn('never-expose-this-test-key', response.content.decode())

    def test_invalid_coordinates_and_missing_query_are_rejected(self):
        responses = (
            self.client.get('/api/china/map/reverse/', {'lat': 91, 'lon': 102}),
            self.client.get('/api/china/map/reverse/', {'lat': 24, 'lon': 181}),
            self.client.get('/api/china/map/search/'),
        )
        self.assertEqual([response.status_code for response in responses], [400, 400, 400])

    def test_map_endpoints_require_authentication(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get('/api/china/map/search/', {'q': '故宫'}).status_code, 401)
        self.assertEqual(
            self.client.get('/api/china/map/reverse/', {'lat': 24, 'lon': 102}).status_code, 401
        )


def amap_poi(name='故宫博物院', location='116.397155,39.916345'):
    return {
        'id': 'B000A83M61', 'name': name, 'address': '景山前街4号',
        'pname': '北京市', 'cityname': '北京市', 'adname': '东城区', 'adcode': '110101',
        'type': '风景名胜;风景名胜;国家级景点', 'location': location,
    }


def amap_reverse_payload():
    return {
        'status': '1',
        'regeocode': {
            'formattedAddress': '云南省玉溪市红塔区玉兴路街道',
            'addressComponent': {
                'province': '云南省', 'city': '玉溪市', 'district': '红塔区',
                'township': '玉兴路街道', 'adcode': '530402',
            },
        },
    }


def run_concurrently(worker, count=5):
    """Run ``worker`` in ``count`` threads released together by a barrier."""
    results = []
    errors = []
    barrier = threading.Barrier(count)

    def target():
        try:
            barrier.wait(timeout=5)
            results.append(worker())
        except Exception as exc:  # pragma: no cover - surfaced by assertions
            errors.append(exc)

    threads = [threading.Thread(target=target) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    return results, errors


class MapSearchCacheTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = CustomUser.objects.create_user(
            username='map-cache-owner', email='map-cache-owner@example.com',
            password='test-password-123',
        )
        self.client.force_authenticate(self.user)

    @patch('china_ext.utils.http.requests.get')
    def test_normalized_search_key_is_served_from_cache(self, get):
        get.return_value = json_response({'status': '1', 'pois': [amap_poi()]})
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            with patch('china_ext.maps.services.cache.set', wraps=cache.set) as cache_set:
                first = self.client.get('/api/china/map/search/', {'q': ' 故宫 ', 'city': 'Beijing'})
                second = self.client.get('/api/china/map/search/', {'q': '故宫', 'city': 'beijing'})

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(second.status_code, 200, second.content)
        self.assertEqual(get.call_count, 1, 'equivalent (q, city, page, size) must share one entry')
        self.assertEqual(first.json(), second.json())
        self.assertTrue(
            any(call.args[2] == 600 for call in cache_set.call_args_list),
            'healthy search results must be cached for 600 seconds',
        )

    @patch('china_ext.utils.http.requests.get')
    def test_different_page_or_size_is_not_served_from_cache(self, get):
        get.return_value = json_response({'status': '1', 'pois': [amap_poi()]})
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            self.client.get('/api/china/map/search/', {'q': '故宫', 'city': '北京'})
            self.client.get('/api/china/map/search/', {'q': '故宫', 'city': '北京', 'page': 2})
            self.client.get('/api/china/map/search/', {'q': '故宫', 'city': '北京', 'size': 10})

        self.assertEqual(get.call_count, 3)

    @patch('china_ext.utils.http.requests.get')
    def test_concurrent_searches_share_one_upstream_call(self, get):
        def slow_route(*args, **kwargs):
            time.sleep(0.15)
            return json_response({'status': '1', 'pois': [amap_poi()]})

        get.side_effect = slow_route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            results, errors = run_concurrently(
                lambda: map_services.search_places('故宫', '北京', 1, 20)
            )

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 5)
        self.assertEqual(get.call_count, 1, 'five concurrent misses share one AMap round')
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(results[0]['provider'], 'amap')

    @patch('china_ext.utils.http.requests.get')
    def test_degraded_search_result_is_not_cached(self, get):
        get.side_effect = [
            requests.Timeout('mock timeout'),
            json_response([{
                'osm_type': 'node', 'osm_id': 123, 'name': '测试餐馆',
                'display_name': '测试餐馆, 北京市', 'lat': '39.9', 'lon': '116.3',
                'category': 'amenity', 'type': 'restaurant',
                'address': {'state': '北京市', 'city': '北京市', 'city_district': '东城区'},
            }]),
            json_response({'status': '1', 'pois': [amap_poi()]}),
        ]
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            first = self.client.get('/api/china/map/search/', {'q': '故宫', 'city': '北京'})
            second = self.client.get('/api/china/map/search/', {'q': '故宫', 'city': '北京'})

        self.assertTrue(first.json()['degraded'])
        self.assertEqual(first.json()['provider'], 'osm')
        self.assertFalse(second.json()['degraded'])
        self.assertEqual(second.json()['provider'], 'amap')
        self.assertEqual(get.call_count, 3, 'a fallback result must never be pinned in the cache')

    @patch('china_ext.utils.http.requests.get')
    def test_concurrent_reverse_requests_share_one_upstream_call(self, get):
        def slow_route(*args, **kwargs):
            time.sleep(0.15)
            return json_response(amap_reverse_payload())

        get.side_effect = slow_route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            results, errors = run_concurrently(
                lambda: map_services.reverse_geocode(24.35123, 102.54891)
            )

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 5)
        self.assertEqual(get.call_count, 1, 'five concurrent reverse misses share one AMap round')
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(results[0]['provider'], 'amap')


class MapThrottleTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = CustomUser.objects.create_user(
            username='map-throttle-owner', email='map-throttle-owner@example.com',
            password='test-password-123',
        )
        self.client.force_authenticate(self.user)

    def _search(self, query='故宫'):
        return self.client.get('/api/china/map/search/', {'q': query})

    def _reverse(self):
        return self.client.get('/api/china/map/reverse/', {'lat': 24.35123, 'lon': 102.54891})

    @override_settings(
        ENABLE_RATE_LIMITS=True,
        RATE_LIMIT_RATES={
            'china_map_search': '2/minute',
            'china_map_reverse': '2/minute',
            'china_weather': '2/minute',
        },
    )
    @patch('china_ext.utils.http.requests.get')
    def test_map_search_and_reverse_are_throttled_per_user(self, get):
        get.return_value = json_response({'status': '1', 'pois': [amap_poi()]})
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            statuses = [self._search().status_code for _ in range(3)]
            reverse_statuses = [self._reverse().status_code for _ in range(3)]

        self.assertEqual(statuses, [200, 200, 429])
        self.assertEqual(reverse_statuses, [200, 200, 429])

    @override_settings(
        ENABLE_RATE_LIMITS=True,
        RATE_LIMIT_RATES={
            'china_map_search': '2/minute',
            'china_map_reverse': '2/minute',
            'china_weather': '2/minute',
        },
    )
    @patch('china_ext.utils.http.requests.get')
    def test_weather_proxy_is_throttled_per_user(self, get):
        get.return_value = json_response({
            'status': '1',
            'lives': [{
                'adcode': '530400', 'city': '玉溪市', 'weather': '多云', 'temperature': '16',
                'winddirection': '东南', 'windpower': '≤3', 'humidity': '52',
            }],
            'forecasts': [],
        })
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            statuses = [
                self.client.get('/api/china/weather/', {'adcode': '530400'}).status_code
                for _ in range(3)
            ]

        self.assertEqual(statuses, [200, 200, 429])

    @override_settings(ENABLE_RATE_LIMITS=False)
    @patch('china_ext.utils.http.requests.get')
    def test_rate_limits_are_off_when_disabled(self, get):
        get.return_value = json_response({'status': '1', 'pois': [amap_poi()]})
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            statuses = [self._search(f'故宫{index}').status_code for index in range(5)]

        self.assertEqual(statuses, [200] * 5)

    @override_settings(
        ENABLE_RATE_LIMITS=True,
        RATE_LIMIT_RATES={
            'china_map_search': '2/minute',
            'china_map_reverse': '2/minute',
            'china_weather': '2/minute',
        },
    )
    def test_anonymous_requests_are_still_unauthorized(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self._search().status_code, 401)
        self.assertEqual(self._reverse().status_code, 401)

