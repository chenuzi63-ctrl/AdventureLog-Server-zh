"""Validated API contracts for integer-cent trip budgets."""

from rest_framework import serializers

from adventures.models import Location

from .models import TripBudget, TripExpense


class TripBudgetSerializer(serializers.ModelSerializer):
    total_budget_cents = serializers.IntegerField(min_value=0, required=False)
    category_limits_json = serializers.JSONField(required=False)

    class Meta:
        model = TripBudget
        fields = ('total_budget_cents', 'category_limits_json', 'note', 'updated_at')
        read_only_fields = ('updated_at',)

    def validate_category_limits_json(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('分类上限必须是 JSON 对象。')
        allowed = set(TripExpense.Category.values)
        for category, limit in value.items():
            if category not in allowed:
                raise serializers.ValidationError(f'未知费用分类：{category}')
            if type(limit) is not int or limit < 0:
                raise serializers.ValidationError('分类上限必须是非负整数分。')
        return value


class TripExpenseSerializer(serializers.ModelSerializer):
    amount_cents = serializers.IntegerField(min_value=1)
    location_id = serializers.PrimaryKeyRelatedField(
        source='location', queryset=Location.objects.all(),
        required=False, allow_null=True,
    )

    class Meta:
        model = TripExpense
        fields = (
            'id', 'trip_id', 'title', 'amount_cents', 'category',
            'spent_date', 'note', 'location_id',
        )
        read_only_fields = ('id', 'trip_id')

    def validate(self, attrs):
        location = attrs.get('location', serializers.empty)
        if location is not serializers.empty and location is not None:
            trip = self.context['trip']
            if not trip.locations.filter(pk=location.pk).exists():
                raise serializers.ValidationError({'location_id': '地点不属于当前行程。'})
        return attrs
