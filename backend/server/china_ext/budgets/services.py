"""Exact integer-cent aggregation shared by budget and dashboard APIs."""

from django.db.models import Sum

from .models import TripBudget, TripExpense


def build_budget_payload(trip, budget=None):
    """Build a live summary from expenses, never from denormalized totals."""
    if budget is None:
        budget = TripBudget.objects.filter(trip=trip).first()

    limits = (budget.category_limits_json if budget else {}) or {}
    if not isinstance(limits, dict):
        limits = {}
    rows = (
        TripExpense.objects.filter(trip=trip)
        .values('category')
        .annotate(total_spent_cents=Sum('amount_cents'))
    )
    spent_by_category = {
        row['category']: row['total_spent_cents']
        for row in rows
    }
    total_spent = sum(spent_by_category.values(), 0)
    total_budget = budget.total_budget_cents if budget else 0

    by_category = []
    for category, _label in TripExpense.Category.choices:
        if category not in spent_by_category and category not in limits:
            continue
        spent = spent_by_category.get(category, 0)
        raw_limit = limits.get(category)
        limit = raw_limit if type(raw_limit) is int and raw_limit >= 0 else None
        by_category.append({
            'category': category,
            'total_spent_cents': spent,
            'limit_cents': limit,
            'remaining_cents': limit - spent if limit is not None else None,
            'is_over_limit': spent > limit if limit is not None else False,
        })

    return {
        'trip_id': str(trip.id),
        'currency': 'CNY',
        'total_budget_cents': total_budget,
        'total_spent_cents': total_spent,
        'remaining_cents': total_budget - total_spent,
        'is_over_budget': total_spent > total_budget,
        'by_category': by_category,
        'category_limits_json': limits,
        'note': budget.note if budget else '',
        'updated_at': budget.updated_at if budget else None,
    }
