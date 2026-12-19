"""Integer-cent budget records owned by the China extension."""

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class TripBudget(models.Model):
    trip = models.OneToOneField(
        'adventures.Collection', on_delete=models.CASCADE, related_name='china_budget'
    )
    total_budget_cents = models.BigIntegerField(
        default=0, validators=[MinValueValidator(0)]
    )
    category_limits_json = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(total_budget_cents__gte=0),
                name='china_trip_budget_nonnegative',
            ),
        ]

    def __str__(self):
        return f'{self.trip.name} budget'


class TripExpense(models.Model):
    class Category(models.TextChoices):
        TRANSPORT = 'transport', '交通'
        LODGING = 'lodging', '住宿'
        TICKET = 'ticket', '门票'
        FOOD = 'food', '餐饮'
        SHOPPING = 'shopping', '购物'
        OTHER = 'other', '其他'

    trip = models.ForeignKey(
        'adventures.Collection', on_delete=models.CASCADE, related_name='china_expenses'
    )
    title = models.CharField(max_length=200)
    amount_cents = models.PositiveBigIntegerField(validators=[MinValueValidator(1)])
    category = models.CharField(max_length=20, choices=Category.choices)
    spent_date = models.DateField()
    note = models.TextField(blank=True, default='')
    location = models.ForeignKey(
        'adventures.Location', on_delete=models.SET_NULL,
        related_name='china_expenses', null=True, blank=True,
    )

    class Meta:
        ordering = ['-spent_date', '-id']
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_cents__gt=0),
                name='china_trip_expense_positive',
            ),
        ]

    def __str__(self):
        return f'{self.title} ({self.amount_cents} CNY cents)'
