from rest_framework.test import APITestCase

from adventures.models import (
    Collection, CollectionMember, Location, Lodging, Transportation,
)
from users.models import CustomUser

from china_ext.trip_ext.models import (
    LocationExtension, LodgingExtension, TransportationExtension,
)


class TripExtensionApiTests(APITestCase):
    def setUp(self):
        password = 'test-password-123'
        self.owner = CustomUser.objects.create_user(
            username='ext-owner', email='ext-owner@example.com', password=password
        )
        self.editor = CustomUser.objects.create_user(
            username='ext-editor', email='ext-editor@example.com', password=password
        )
        self.viewer = CustomUser.objects.create_user(
            username='ext-viewer', email='ext-viewer@example.com', password=password
        )
        self.stranger = CustomUser.objects.create_user(
            username='ext-stranger', email='ext-stranger@example.com', password=password
        )
        self.trip = Collection.objects.create(user=self.owner, name='云南行程', type='trip')
        self.trip.shared_with.add(self.editor, self.viewer)
        CollectionMember.objects.filter(collection=self.trip, user=self.viewer).update(role='viewer')
        self.transportation = Transportation.objects.create(
            user=self.owner, collection=self.trip, type='train', name='G79 北京至昆明'
        )
        self.lodging = Lodging.objects.create(
            user=self.owner, collection=self.trip, name='玉溪酒店'
        )
        self.location = Location.objects.create(user=self.owner, name='故宫博物院')
        self.location.collections.add(self.trip)
        self.client.force_authenticate(self.owner)

    def url(self, kind, parent):
        return f'/api/china/trip-ext/{kind}/{parent.id}/'

    def assert_full_crud(self, kind, parent, extension_model, payload, patch_payload):
        url = self.url(kind, parent)
        initial = self.client.get(url)
        self.assertEqual(initial.status_code, 200, initial.content)
        self.assertTrue(all(value is None for value in initial.json()['china_ext'].values()))

        created = self.client.put(url, {'china_ext': payload}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()['id'], str(parent.id))
        for field, value in payload.items():
            self.assertEqual(created.json()['china_ext'][field], value)

        updated = self.client.patch(url, patch_payload, format='json')
        self.assertEqual(updated.status_code, 200, updated.content)
        for field, value in patch_payload.items():
            self.assertEqual(updated.json()['china_ext'][field], value)
        self.assertEqual(extension_model.objects.count(), 1)

        readback = self.client.get(url)
        self.assertEqual(readback.status_code, 200)
        for field, value in patch_payload.items():
            self.assertEqual(readback.json()['china_ext'][field], value)

        deleted = self.client.delete(url)
        self.assertEqual(deleted.status_code, 204, deleted.content)
        self.assertFalse(extension_model.objects.exists())
        after_delete = self.client.get(url)
        self.assertTrue(all(value is None for value in after_delete.json()['china_ext'].values()))

    def test_transportation_full_crud_and_all_contract_fields(self):
        self.assert_full_crud(
            'transportation', self.transportation, TransportationExtension,
            {
                'transport_mode': 'high_speed_rail',
                'terminal_or_waiting_area': '北京南站 二楼候车厅',
                'gate': '12A',
                'seat': '05车 12F',
                'boarding_time': '2026-12-25T08:15:00+08:00',
                'highway_or_distance_note': '约1200km',
                'booking_note': '12306 已出票，刷身份证进站',
            },
            {'gate': '8B', 'seat': '02车 01A'},
        )

    def test_lodging_full_crud_and_all_contract_fields(self):
        self.assert_full_crud(
            'lodging', self.lodging, LodgingExtension,
            {
                'room_type': '大床房（含双早）',
                'phone': '0877-0000000',
                'nearby_transit': '距地铁1号线步行5分钟',
                'booking_channel_note': '携程预订，14:00后入住',
            },
            {'room_type': '双床房', 'phone': None},
        )

    def test_location_full_crud_and_all_contract_fields(self):
        self.assert_full_crud(
            'location', self.location, LocationExtension,
            {
                'reservation_required': True,
                'reservation_platform': '官方微信小程序',
                'reservation_time': '2026-12-26T09:00:00+08:00',
                'opening_hours': '08:30-17:00（周一闭馆）',
                'ticket_price_note': '旺季 60 元',
            },
            {'reservation_required': False, 'ticket_price_note': '淡季 40 元'},
        )

    def test_patch_preserves_omitted_fields_and_put_clears_them(self):
        for kind, existing, changes in (
            ('transportation', {'booking_note': '已出票'}, {'gate': '8B'}),
            ('lodging', {'phone': '0877-0000000'}, {'room_type': '双床房'}),
            ('location', {'reservation_required': True}, {'opening_hours': '全天'}),
        ):
            with self.subTest(kind=kind):
                url = self.url(kind, getattr(self, kind))
                created = self.client.put(url, existing, format='json')
                self.assertEqual(created.status_code, 201, created.content)

                patched = self.client.patch(url, changes, format='json')
                self.assertEqual(patched.status_code, 200, patched.content)
                expected = {**created.json()['china_ext'], **existing, **changes}
                self.assertEqual(patched.json()['china_ext'], expected)
                self.assertEqual(self.client.get(url).json()['china_ext'], expected)

                replaced = self.client.put(url, {'china_ext': changes}, format='json')
                self.assertEqual(replaced.status_code, 200, replaced.content)
                expected = {field: changes.get(field) for field in expected}
                self.assertEqual(replaced.json()['china_ext'], expected)
                self.assertEqual(self.client.get(url).json()['china_ext'], expected)

    def test_naive_datetimes_default_to_asia_shanghai(self):
        response = self.client.patch(
            self.url('transportation', self.transportation),
            {'boarding_time': '2026-12-25T08:15:00'}, format='json',
        )

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['china_ext']['boarding_time'], '2026-12-25T08:15:00+08:00')

    def test_batch_query_returns_all_trip_records_and_does_not_require_existing_extensions(self):
        TransportationExtension.objects.create(
            transportation=self.transportation, transport_mode='train', gate='6A'
        )
        LodgingExtension.objects.create(lodging=self.lodging, room_type='大床房')
        LocationExtension.objects.create(location=self.location, reservation_required=True)

        for kind, parent in (
            ('transportation', self.transportation),
            ('lodging', self.lodging),
            ('location', self.location),
        ):
            with self.subTest(kind=kind):
                response = self.client.get(
                    f'/api/china/trip-ext/{kind}/', {'trip_id': str(self.trip.id)}
                )
                self.assertEqual(response.status_code, 200, response.content)
                payload = response.json()
                self.assertEqual(payload['trip_id'], str(self.trip.id))
                self.assertEqual([row['id'] for row in payload['results']], [str(parent.id)])

        uninitialized = self.client.get(
            '/api/china/trip-ext/lodging/', {'trip_id': str(self.trip.id)}
        )
        self.assertEqual(uninitialized.json()['results'][0]['china_ext']['room_type'], '大床房')

    def test_batch_query_is_isolated_to_requested_trip(self):
        other_trip = Collection.objects.create(user=self.owner, name='另一行程', type='trip')
        Transportation.objects.create(
            user=self.owner, collection=other_trip, type='train', name='另一车次'
        )
        response = self.client.get(
            '/api/china/trip-ext/transportation/', {'trip_id': str(self.trip.id)}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['results']), 1)
        self.assertEqual(response.json()['results'][0]['id'], str(self.transportation.id))

    def test_editor_can_write_and_viewer_can_read_but_cannot_write(self):
        self.client.force_authenticate(self.editor)
        edited = self.client.patch(
            self.url('transportation', self.transportation), {'gate': '3A'}, format='json'
        )
        self.assertEqual(edited.status_code, 201, edited.content)

        self.client.force_authenticate(self.viewer)
        read = self.client.get(self.url('transportation', self.transportation))
        self.assertEqual(read.status_code, 200)
        self.assertEqual(read.json()['china_ext']['gate'], '3A')
        forbidden = self.client.patch(
            self.url('lodging', self.lodging), {'room_type': '越权修改'}, format='json'
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertFalse(LodgingExtension.objects.exists())
        batch = self.client.get('/api/china/trip-ext/location/', {'trip_id': str(self.trip.id)})
        self.assertEqual(batch.status_code, 200)

    def test_stranger_and_anonymous_cannot_read_or_write_private_extensions(self):
        for user in (self.stranger, None):
            self.client.force_authenticate(user=user)
            read = self.client.get(self.url('location', self.location))
            write = self.client.patch(
                self.url('location', self.location), {'reservation_required': True}, format='json'
            )
            batch = self.client.get(
                '/api/china/trip-ext/location/', {'trip_id': str(self.trip.id)}
            )
            self.assertIn(read.status_code, (401, 403, 404))
            self.assertIn(write.status_code, (401, 403, 404))
            self.assertIn(batch.status_code, (401, 403, 404))
            self.assertFalse(LocationExtension.objects.exists())

    def test_invalid_mode_and_batch_parameters_are_rejected_without_writes(self):
        invalid_mode = self.client.patch(
            self.url('transportation', self.transportation),
            {'transport_mode': 'rocket'}, format='json',
        )
        self.assertEqual(invalid_mode.status_code, 400)
        self.assertFalse(TransportationExtension.objects.exists())
        self.assertEqual(self.client.get('/api/china/trip-ext/lodging/').status_code, 400)
        self.assertEqual(
            self.client.get('/api/china/trip-ext/lodging/', {'trip_id': 'not-a-uuid'}).status_code,
            400,
        )
        self.assertEqual(self.client.get('/api/china/trip-ext/unknown/', {'trip_id': str(self.trip.id)}).status_code, 404)

    def test_models_have_only_optional_contract_fields_and_no_identity_document_columns(self):
        expected = {
            TransportationExtension: {
                'transportation', 'transport_mode', 'terminal_or_waiting_area', 'gate', 'seat',
                'boarding_time', 'highway_or_distance_note', 'booking_note',
            },
            LodgingExtension: {'lodging', 'room_type', 'phone', 'nearby_transit', 'booking_channel_note'},
            LocationExtension: {
                'location', 'reservation_required', 'reservation_platform', 'reservation_time',
                'opening_hours', 'ticket_price_note',
            },
        }
        for model, fields in expected.items():
            actual = {field.name for field in model._meta.fields if field.name != 'id'}
            self.assertEqual(actual, fields)
            for field in model._meta.fields:
                if field.name != 'id':
                    self.assertTrue(field.null or field.name in ('transportation', 'lodging', 'location'))
            self.assertFalse(any('passport' in name or 'identity' in name for name in actual))

    def test_collection_extensions_match_detail_in_one_extension_query(self):
        from china_ext.trip_ext.views import _collection_extensions

        TransportationExtension.objects.create(
            transportation=self.transportation, gate='12A', boarding_time='2026-12-25T08:15:00+08:00',
        )
        LodgingExtension.objects.create(lodging=self.lodging, room_type='suite')
        LocationExtension.objects.create(location=self.location, reservation_required=False)
        other = Location.objects.create(user=self.owner, name='Outside trip')
        LocationExtension.objects.create(location=other, reservation_required=True)
        with self.assertNumQueries(1):
            self.assertEqual(len(list(_collection_extensions(self.trip))), 3)
        self.client.force_authenticate(self.viewer)
        expected = {}
        for kind in ('transportation', 'lodging', 'location'):
            parent = getattr(self, kind)
            expected[kind] = {str(parent.id): self.client.get(self.url(kind, parent)).json()}
        response = self.client.get(f'/api/china/collections/{self.trip.id}/trip-ext/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected)

    def test_collection_extensions_empty_and_missing(self):
        empty = Collection.objects.create(user=self.owner, name='Empty', type='trip')
        for trip in (empty, self.trip):
            response = self.client.get(f'/api/china/collections/{trip.id}/trip-ext/')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'transportation': {}, 'lodging': {}, 'location': {}})
        url = f'/api/china/collections/{empty.id}/trip-ext/'
        empty.delete()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_collection_extensions_respect_private_plan_and_public_story(self):
        LodgingExtension.objects.create(lodging=self.lodging, room_type='suite')
        url = f'/api/china/collections/{self.trip.id}/trip-ext/'
        self.client.force_authenticate(self.stranger)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.trip.visibility = Collection.Visibility.PUBLIC
        self.trip.save()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'transportation': {}, 'lodging': {}, 'location': {}})
        self.client.force_authenticate(self.owner)
        self.assertIn(str(self.lodging.id), self.client.get(url).json()['lodging'])
