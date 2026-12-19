from rest_framework.test import APITestCase

from adventures.models import Collection, CollectionMember, Location
from users.models import CustomUser

from china_ext.budgets.models import TripBudget, TripExpense


class BudgetApiTests(APITestCase):
    def setUp(self):
        password = 'test-password-123'
        self.owner = CustomUser.objects.create_user(
            username='budget-owner', email='budget-owner@example.com', password=password,
        )
        self.editor = CustomUser.objects.create_user(
            username='budget-editor', email='budget-editor@example.com', password=password,
        )
        self.viewer = CustomUser.objects.create_user(
            username='budget-viewer', email='budget-viewer@example.com', password=password,
        )
        self.stranger = CustomUser.objects.create_user(
            username='budget-stranger', email='budget-stranger@example.com', password=password,
        )
        self.trip = Collection.objects.create(user=self.owner, name='成都周末', type='trip')
        self.trip.shared_with.add(self.editor, self.viewer)
        CollectionMember.objects.filter(collection=self.trip, user=self.viewer).update(role='viewer')
        self.client.force_authenticate(self.owner)

    def budget_url(self, trip=None):
        trip = trip or self.trip
        return f'/api/china/budgets/{trip.id}/'

    def expenses_url(self, trip=None):
        return f'{self.budget_url(trip)}expenses/'

    def expense_url(self, expense, trip=None):
        return f'{self.expenses_url(trip)}{expense.id}/'

    def create_expense(self, **overrides):
        payload = {
            'title': '高铁票',
            'amount_cents': 1234,
            'category': 'transport',
            'spent_date': '2026-12-19',
            'note': '二等座',
        }
        payload.update(overrides)
        response = self.client.post(self.expenses_url(), payload, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        return TripExpense.objects.get(pk=response.json()['id'])

    def category_rows(self, response):
        return {row['category']: row for row in response.json()['by_category']}

    def test_empty_budget_and_put_patch_contract(self):
        empty = self.client.get(self.budget_url())
        self.assertEqual(empty.status_code, 200, empty.content)
        self.assertEqual(empty.json()['total_budget_cents'], 0)
        self.assertEqual(empty.json()['total_spent_cents'], 0)
        self.assertEqual(empty.json()['remaining_cents'], 0)
        self.assertFalse(empty.json()['is_over_budget'])
        self.assertEqual(empty.json()['by_category'], [])

        created = self.client.put(self.budget_url(), {
            'total_budget_cents': 10001,
            'category_limits_json': {'food': 5000},
            'note': '含纪念品',
        }, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()['currency'], 'CNY')
        self.assertEqual(created.json()['total_budget_cents'], 10001)
        self.assertEqual(created.json()['category_limits_json'], {'food': 5000})

        updated = self.client.patch(self.budget_url(), {'total_budget_cents': 9000}, format='json')
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()['total_budget_cents'], 9000)
        self.assertEqual(updated.json()['note'], '含纪念品')
        self.assertEqual(TripBudget.objects.filter(trip=self.trip).count(), 1)

    def test_expense_crud_refreshes_summary_and_category_statistics(self):
        self.client.put(self.budget_url(), {'total_budget_cents': 10000}, format='json')
        transport = self.create_expense()
        food = self.create_expense(
            title='火锅', amount_cents=66, category='food', spent_date='2026-12-18',
        )

        response = self.client.get(self.budget_url())
        self.assertEqual(response.json()['total_spent_cents'], 1300)
        self.assertEqual(response.json()['remaining_cents'], 8700)
        rows = self.category_rows(response)
        self.assertEqual(rows['transport']['total_spent_cents'], 1234)
        self.assertEqual(rows['food']['total_spent_cents'], 66)

        listed = self.client.get(self.expenses_url())
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()['count'], 2)
        self.assertEqual(listed.json()['results'][0]['id'], transport.id)

        patched = self.client.patch(self.expense_url(food), {
            'title': '购物', 'amount_cents': 2000, 'category': 'shopping',
        }, format='json')
        self.assertEqual(patched.status_code, 200, patched.content)
        response = self.client.get(self.budget_url())
        self.assertEqual(response.json()['total_spent_cents'], 3234)
        rows = self.category_rows(response)
        self.assertNotIn('food', rows)
        self.assertEqual(rows['shopping']['total_spent_cents'], 2000)

        self.assertEqual(self.client.delete(self.expense_url(food)).status_code, 204)
        response = self.client.get(self.budget_url())
        self.assertEqual(response.json()['total_spent_cents'], 1234)
        self.assertNotIn('shopping', self.category_rows(response))
        self.assertEqual(self.client.delete(self.expense_url(transport)).status_code, 204)
        self.assertEqual(self.client.get(self.budget_url()).json()['total_spent_cents'], 0)

    def test_over_budget_and_category_limit_use_integer_subtraction(self):
        self.client.put(self.budget_url(), {
            'total_budget_cents': 100,
            'category_limits_json': {'food': 70},
        }, format='json')
        self.create_expense(title='正餐', amount_cents=80, category='food')
        self.create_expense(title='门票', amount_cents=30, category='ticket')

        response = self.client.get(self.budget_url())
        self.assertEqual(response.json()['total_spent_cents'], 110)
        self.assertEqual(response.json()['remaining_cents'], -10)
        self.assertTrue(response.json()['is_over_budget'])
        food = self.category_rows(response)['food']
        self.assertEqual(food['limit_cents'], 70)
        self.assertEqual(food['remaining_cents'], -10)
        self.assertTrue(food['is_over_limit'])

    def test_large_integer_cents_have_no_float_rounding(self):
        first = 9007199254740993
        second = 2
        self.client.put(self.budget_url(), {'total_budget_cents': first + second}, format='json')
        self.create_expense(amount_cents=first)
        self.create_expense(title='零头', amount_cents=second, category='other')

        response = self.client.get(self.budget_url())
        self.assertEqual(response.json()['total_spent_cents'], first + second)
        self.assertEqual(response.json()['remaining_cents'], 0)
        self.assertFalse(response.json()['is_over_budget'])

    def test_editor_can_write_viewer_reads_only_and_strangers_are_isolated(self):
        self.client.force_authenticate(self.editor)
        created = self.client.put(self.budget_url(), {'total_budget_cents': 500}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        expense = self.create_expense(amount_cents=100)

        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(self.budget_url()).status_code, 200)
        self.assertEqual(self.client.get(self.expenses_url()).status_code, 200)
        self.assertEqual(self.client.put(
            self.budget_url(), {'total_budget_cents': 1}, format='json',
        ).status_code, 403)
        self.assertEqual(self.client.post(self.expenses_url(), {
            'title': '越权', 'amount_cents': 1, 'category': 'other', 'spent_date': '2026-12-19',
        }, format='json').status_code, 403)
        self.assertEqual(self.client.delete(self.expense_url(expense)).status_code, 403)

        for user in (self.stranger, None):
            self.client.force_authenticate(user)
            self.assertIn(self.client.get(self.budget_url()).status_code, (401, 403, 404))
            self.assertIn(self.client.put(
                self.budget_url(), {'total_budget_cents': 1}, format='json',
            ).status_code, (401, 403, 404))
        self.assertEqual(TripBudget.objects.get(trip=self.trip).total_budget_cents, 500)
        self.assertEqual(TripExpense.objects.filter(trip=self.trip).count(), 1)

    def test_expense_detail_and_location_are_scoped_to_the_url_trip(self):
        expense = self.create_expense()
        other_trip = Collection.objects.create(user=self.owner, name='另一行程', type='trip')
        wrong_trip = self.client.patch(
            self.expense_url(expense, other_trip), {'amount_cents': 999}, format='json',
        )
        self.assertEqual(wrong_trip.status_code, 404)
        expense.refresh_from_db()
        self.assertEqual(expense.amount_cents, 1234)

        outside = Location.objects.create(user=self.owner, name='行程外地点')
        rejected = self.client.post(self.expenses_url(), {
            'title': '错误关联', 'amount_cents': 10, 'category': 'ticket',
            'spent_date': '2026-12-19', 'location_id': str(outside.id),
        }, format='json')
        self.assertEqual(rejected.status_code, 400)

        inside = Location.objects.create(user=self.owner, name='武侯祠', location='成都')
        inside.collections.add(self.trip)
        accepted = self.client.post(self.expenses_url(), {
            'title': '门票', 'amount_cents': 5000, 'category': 'ticket',
            'spent_date': '2026-12-19', 'location_id': str(inside.id),
        }, format='json')
        self.assertEqual(accepted.status_code, 201, accepted.content)
        self.assertEqual(accepted.json()['location_id'], str(inside.id))

    def test_invalid_amount_category_and_limits_do_not_write(self):
        for amount in (0, -1, 1.5):
            with self.subTest(amount=amount):
                response = self.client.post(self.expenses_url(), {
                    'title': '无效金额', 'amount_cents': amount,
                    'category': 'other', 'spent_date': '2026-12-19',
                }, format='json')
                self.assertEqual(response.status_code, 400)
        invalid_category = self.client.post(self.expenses_url(), {
            'title': '无效分类', 'amount_cents': 1,
            'category': 'luxury', 'spent_date': '2026-12-19',
        }, format='json')
        self.assertEqual(invalid_category.status_code, 400)
        for limits in ([100], {'food': -1}, {'food': 1.5}, {'unknown': 100}, {'food': True}):
            with self.subTest(limits=limits):
                response = self.client.put(
                    self.budget_url(), {'category_limits_json': limits}, format='json',
                )
                self.assertEqual(response.status_code, 400)
        self.assertFalse(TripExpense.objects.exists())
        self.assertFalse(TripBudget.objects.exists())
