import os
import threading
import time
from datetime import datetime
from unittest.mock import patch

import requests
from django.core.cache import cache
from rest_framework.test import APITestCase

from china_ext.regions.models import ChinaRegion
from china_ext.regions.services import make_wgs84_point
from china_ext.weather import services as weather_services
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
            'date': datetime.now(weather_services.SHANGHAI).date().isoformat(),
            'week': '5', 'dayweather': '晴', 'nightweather': '多云',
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
        self.assertFalse(response.json()['stale'])
        weather_sets = [
            call for call in cache_set.call_args_list
            if isinstance(call.args[0], str) and call.args[0].startswith('china:weather:')
        ]
        fresh_timeouts = [
            call.args[2] for call in weather_sets
            if call.args[2] in (1800, 10800)
        ]
        timeouts = {call.args[0]: call.args[2] for call in weather_sets}
        self.assertEqual(fresh_timeouts, [1800, 10800])
        self.assertEqual(timeouts[weather_services._stale_key('live', '530400')], 604800)
        self.assertEqual(timeouts[weather_services._stale_key('forecast', '530400')], 86400)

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

    @patch('china_ext.utils.http.requests.get')
    def test_expired_fresh_entry_falls_back_to_stale_when_upstream_fails(self, get):
        def route(*args, **kwargs):
            if kwargs['params']['extensions'] == 'base':
                return json_response({'status': '1', 'lives': [live()]})
            return json_response({'status': '1', 'forecasts': [forecast()]})

        get.side_effect = route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            first = self.client.get('/api/china/weather/', {'adcode': '530400'})
            self.assertEqual(first.status_code, 200)
            self.assertFalse(first.json()['stale'])
            first_updated_at = first.json()['updated_at']

            cache.delete(weather_services._cache_key('live', '530400'))
            cache.delete(weather_services._cache_key('forecast', '530400'))
            get.side_effect = requests.Timeout('mock timeout')

            second = self.client.get('/api/china/weather/', {'adcode': '530400'})

        self.assertEqual(second.status_code, 200, second.content)
        payload = second.json()
        self.assertTrue(payload['stale'])
        self.assertEqual(payload['updated_at'], first_updated_at)
        self.assertEqual(payload['live']['temperature_c'], 16)
        self.assertEqual(payload['forecasts'][0]['high_c'], 20)
        self.assertEqual(get.call_count, 6, 'both upstream calls failed twice after the initial fill')

    @patch('china_ext.utils.http.requests.get')
    def test_upstream_failure_without_stale_returns_503_and_backs_off(self, get):
        get.side_effect = requests.Timeout('mock timeout')
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            first = self.client.get('/api/china/weather/', {'adcode': '530400'})
            self.assertEqual(get.call_count, 4, 'both live and forecast retry once')
            second = self.client.get('/api/china/weather/', {'adcode': '530400'})

        self.assertEqual(first.status_code, 503)
        self.assertEqual(second.status_code, 503)
        self.assertEqual(get.call_count, 4, 'failure backoff must suppress both retries on the second request')

    @patch.object(weather_services, '_fetch_forecast')
    @patch.object(weather_services, '_fetch_live', side_effect=weather_services.UpstreamError('timeout'))
    def test_live_failure_without_cache_returns_cached_forecast(self, fetch_live, fetch_forecast):
        fetched_at = weather_services._now_iso()
        cache.set(weather_services._cache_key('forecast', '530400'), {
            'value': forecast(), 'fetched_at': fetched_at,
        }, weather_services.FORECAST_CACHE_SECONDS)

        response = self.client.get('/api/china/weather/', {'adcode': '530400'})

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertIsNone(payload['live'])
        self.assertEqual(payload['forecasts'][0]['high_c'], 20)
        self.assertEqual(payload['updated_at'], fetched_at)
        self.assertFalse(payload['stale'])
        fetch_live.assert_called_once_with('530400')
        fetch_forecast.assert_not_called()

    @patch.object(weather_services, '_fetch_forecast', return_value=None)
    @patch.object(weather_services, '_fetch_live', side_effect=weather_services.UpstreamError('timeout'))
    def test_live_failure_and_empty_forecast_return_503(self, fetch_live, fetch_forecast):
        response = self.client.get('/api/china/weather/', {'adcode': '530400'})
        self.assertEqual(response.status_code, 503)
        fetch_forecast.assert_called_once_with('530400')

    @patch.object(weather_services, 'timezone')
    @patch.object(weather_services, '_fetch_forecast')
    def test_fresh_forecast_drops_yesterday_at_shanghai_midnight(self, fetch_forecast, clock):
        clock.now.return_value = datetime.fromisoformat('2026-12-27T15:55:00+00:00')
        dates = ['2026-12-27', '2026-12-28', '2026-12-29']
        fetch_forecast.return_value = {**forecast(), 'casts': [{'date': day} for day in dates]}
        with patch.object(weather_services, '_fetch_live', return_value=live()):
            before = weather_services.get_weather(adcode='530400')
            clock.now.return_value = datetime.fromisoformat('2026-12-27T16:00:00+00:00')
            after = weather_services.get_weather(adcode='530400')

        self.assertEqual([day['date'] for day in before['forecasts']], dates)
        self.assertEqual([day['date'] for day in after['forecasts']], dates[1:])
        self.assertFalse(after['stale'])
        self.assertEqual(after['updated_at'], before['updated_at'])
        fetch_forecast.assert_called_once_with('530400')

    @patch.object(weather_services, 'timezone')
    def test_fully_expired_fresh_forecast_does_not_age_live_weather(self, clock):
        clock.now.return_value = datetime.fromisoformat('2026-12-27T16:05:00+00:00')
        live_fetched = '2026-12-28T00:03:00+08:00'
        cache.set(weather_services._cache_key('live', '530400'), {
            'value': live(), 'fetched_at': live_fetched,
        })
        cache.set(weather_services._cache_key('forecast', '530400'), {
            'value': {**forecast(), 'casts': [{'date': '2026-12-27'}]},
            'fetched_at': '2026-12-27T23:30:00+08:00',
        })

        payload = weather_services.get_weather(adcode='530400')
        self.assertEqual(payload['forecasts'], [])
        self.assertEqual(payload['updated_at'], live_fetched)

    def _seed_forecast_fallback(self, dates, fetched_at, *, cooling_down=True):
        cache.set(weather_services._cache_key('live', '530400'), {
            'value': live(), 'fetched_at': '2026-12-28T00:01:00+08:00',
        })
        cache.set(weather_services._stale_key('forecast', '530400'), {
            'value': {**forecast(), 'casts': [{'date': day} for day in dates]},
            'fetched_at': fetched_at,
        })
        if cooling_down:
            cache.set(weather_services._fail_key('forecast', '530400'), 1, 10)

    @patch.object(weather_services, 'timezone')
    def test_stale_forecast_must_cover_today_in_shanghai_and_be_under_one_day_old(self, clock):
        clock.now.return_value = datetime.fromisoformat('2026-12-27T16:02:00+00:00')
        for dates, fetched_at in [
            (['2026-12-26', '2026-12-27'], '2026-12-27T23:00:00+08:00'),
            (['2026-12-28'], '2026-12-27T00:02:00+08:00'),
            (['2026-12-28', 'invalid'], '2026-12-27T23:00:00+08:00'),
            ([], '2026-12-27T23:00:00+08:00'),
        ]:
            with self.subTest(dates=dates, fetched_at=fetched_at):
                self._seed_forecast_fallback(dates, fetched_at)
                payload = weather_services.get_weather(adcode='530400')
                self.assertEqual(payload['forecasts'], [])
                self.assertFalse(payload['stale'])
                self.assertEqual(payload['updated_at'], '2026-12-28T00:01:00+08:00')

    @patch.object(weather_services, 'timezone')
    def test_valid_stale_forecast_keeps_today_and_uses_older_timestamp(self, clock):
        clock.now.return_value = datetime.fromisoformat('2026-12-27T16:02:00+00:00')
        fetched_at = '2026-12-27T23:00:00+08:00'
        self._seed_forecast_fallback(['2026-12-27', '2026-12-28'], fetched_at)
        with self.assertLogs(weather_services.logger, level='WARNING') as logs:
            response = self.client.get('/api/china/weather/', {'adcode': '530400'})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['stale'])
        self.assertEqual([day['date'] for day in payload['forecasts']], ['2026-12-28'])
        self.assertEqual(payload['updated_at'], fetched_at)
        self.assertIn('age_seconds=3720', logs.output[0])

    def test_fresh_data_uses_earliest_instant_across_timezones(self):
        cache.set(weather_services._cache_key('live', '530400'), {
            'value': live(), 'fetched_at': '2026-12-28T00:01:00+00:00',
        })
        cache.set(weather_services._cache_key('forecast', '530400'), {
            'value': forecast(), 'fetched_at': '2026-12-28T07:59:00+08:00',
        })
        payload = weather_services.get_weather(adcode='530400')
        self.assertFalse(payload['stale'])
        self.assertEqual(payload['updated_at'], '2026-12-28T07:59:00+08:00')

    @patch('china_ext.weather.services.time.sleep')
    @patch('china_ext.utils.http.requests.get')
    def test_transient_failure_retries_once_then_caches_success(self, get, sleep):
        get.side_effect = [
            requests.Timeout('mock timeout'),
            json_response({'status': '1', 'lives': [live()]}),
            json_response({'status': '1', 'forecasts': [forecast()]}),
        ]
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            payload = weather_services.get_weather(adcode='530400')
            self.assertEqual(weather_services.get_weather(adcode='530400'), payload)
        self.assertFalse(payload['stale'])
        self.assertEqual(payload['live']['temperature_c'], 16)
        sleep.assert_called_once_with(0.4)
        self.assertEqual(get.call_count, 3)
        self.assertEqual(cache.get(weather_services.UPSTREAM_COUNTER_KEY), 3)
        self.assertIsNone(cache.get(weather_services._fail_key('live', '530400')))

    @patch.object(weather_services, 'timezone')
    @patch('china_ext.weather.services.time.sleep')
    @patch('china_ext.weather.services.get_upstream_json')
    def test_amap_failure_and_stale_warnings_exclude_secrets_and_urls(self, upstream, sleep, clock):
        clock.now.return_value = datetime.fromisoformat('2026-12-28T00:02:00+08:00')
        self._seed_forecast_fallback(['2026-12-28'], '2026-12-27T23:00:00+08:00', cooling_down=False)
        marker = 'SENSITIVE_TEST_VALUE'
        upstream.side_effect = [
            {'status': '0', 'info': 'CUQPS_HAS_EXCEEDED_THE_LIMIT', 'infocode': '10021'},
            {'status': '0', 'info': marker, 'infocode': weather_services.AMAP_WEATHER_URL},
        ]
        with patch.dict(os.environ, {'AMAP_API_KEY': marker}), self.assertLogs(
            weather_services.logger, level='WARNING',
        ) as logs, patch.object(cache, 'set', wraps=cache.set) as cache_set:
            payload = weather_services.get_weather(adcode='530400')
        self.assertTrue(payload['stale'])
        sleep.assert_called_once_with(0.4)
        cache_set.assert_any_call(weather_services._fail_key('forecast', '530400'), 1, 10)
        output = '\n'.join(logs.output)
        self.assertIn('kind=forecast status=0 info=CUQPS_HAS_EXCEEDED_THE_LIMIT infocode=10021', output)
        self.assertIn('stale fallback kind=forecast error=UpstreamError age_seconds=3720', output)
        for forbidden in (marker, 'key=', weather_services.AMAP_WEATHER_URL, '530400'):
            self.assertNotIn(forbidden, output)

    @patch('china_ext.utils.http.requests.get')
    def test_concurrent_requests_coalesce_into_single_upstream_round(self, get):
        def slow_route(*args, **kwargs):
            time.sleep(0.15)
            if kwargs['params']['extensions'] == 'base':
                return json_response({'status': '1', 'lives': [live()]})
            return json_response({'status': '1', 'forecasts': [forecast()]})

        get.side_effect = slow_route
        results = []
        errors = []
        barrier = threading.Barrier(5)

        def worker():
            try:
                barrier.wait(timeout=5)
                results.append(weather_services.get_weather(adcode='530400'))
            except Exception as exc:  # pragma: no cover - surfaced by assertion
                errors.append(exc)

        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            threads = [threading.Thread(target=worker) for _ in range(5)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=15)

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 5)
        self.assertTrue(all(result['live']['temperature_c'] == 16 for result in results))
        self.assertEqual(get.call_count, 2, 'five concurrent requests share one base + one all call')

    @patch('china_ext.utils.http.requests.get')
    def test_city_name_uses_local_region_table_before_upstream_and_caches_resolution(self, get):
        ChinaRegion.objects.create(
            adcode='530400', name='玉溪市', level=ChinaRegion.Level.CITY,
            parent_adcode='530000', center=make_wgs84_point(102.54, 24.35),
        )

        def route(*args, **kwargs):
            self.assertEqual(kwargs['params']['city'], '530400')
            if kwargs['params']['extensions'] == 'base':
                return json_response({'status': '1', 'lives': [live()]})
            return json_response({'status': '1', 'forecasts': [forecast()]})

        get.side_effect = route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            with patch('china_ext.weather.services.cache.set', wraps=cache.set) as cache_set:
                first = self.client.get('/api/china/weather/', {'city': '玉溪市'})
                second = self.client.get('/api/china/weather/', {'city': '玉溪市'})

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(second.status_code, 200, second.content)
        self.assertEqual(first.json()['resolved_adcode'], '530400')
        self.assertEqual(get.call_count, 2, 'second request must be served from cache')
        resolution_sets = [
            call for call in cache_set.call_args_list
            if call.args[2] == 7 * 24 * 60 * 60 and call.args[1] == '530400'
        ]
        self.assertTrue(resolution_sets, 'city -> adcode resolution must be cached for 7 days')

    @patch('china_ext.utils.http.requests.get')
    def test_learned_city_adcode_is_reused_for_seven_days(self, get):
        def route(*args, **kwargs):
            self.assertIn(kwargs['params']['city'], ('玉溪市', '530400'))
            if kwargs['params']['extensions'] == 'base':
                return json_response({'status': '1', 'lives': [live()]})
            return json_response({'status': '1', 'forecasts': [forecast()]})

        get.side_effect = route
        with patch.dict(os.environ, {'AMAP_API_KEY': 'unit-test-amap-key'}):
            first = self.client.get('/api/china/weather/', {'city': '玉溪市'})
            self.assertEqual(first.status_code, 200, first.content)
            # Fresh weather entries expire, but the learned adcode mapping survives.
            cache.delete(weather_services._cache_key('live', '玉溪市'))
            cache.delete(weather_services._cache_key('forecast', '玉溪市'))
            second = self.client.get('/api/china/weather/', {'city': '玉溪市'})

        self.assertEqual(second.status_code, 200, second.content)
        self.assertEqual(second.json()['resolved_adcode'], '530400')
        identifiers = [call.kwargs['params']['city'] for call in get.call_args_list]
        self.assertEqual(identifiers[:2], ['玉溪市', '玉溪市'])
        self.assertEqual(identifiers[2:], ['530400', '530400'])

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
