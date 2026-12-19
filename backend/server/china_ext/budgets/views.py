"""Permission-aware budget and expense endpoints."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from adventures.access.audience import can_edit, is_member
from adventures.models import Collection
from adventures.permissions import IsOwnerOrSharedWithFullAccess

from .models import TripBudget, TripExpense
from .serializers import TripBudgetSerializer, TripExpenseSerializer
from .services import build_budget_payload


class TripAccessMixin:
    permission_classes = [IsOwnerOrSharedWithFullAccess]

    def get_trip(self, request, trip_id, *, write=False):
        trip = get_object_or_404(Collection, pk=trip_id)
        if not is_member(request, trip):
            # Match the official private-plan behavior and avoid disclosing trip existence.
            raise NotFound('行程不存在。')
        if write and not can_edit(request, trip):
            raise PermissionDenied('你没有权限修改该行程预算。')
        return trip


class TripBudgetView(TripAccessMixin, APIView):
    def get(self, request, trip_id):
        trip = self.get_trip(request, trip_id)
        return Response(build_budget_payload(trip))

    def put(self, request, trip_id):
        return self._write(request, trip_id, partial=False)

    def patch(self, request, trip_id):
        return self._write(request, trip_id, partial=True)

    def _write(self, request, trip_id, *, partial):
        trip = self.get_trip(request, trip_id, write=True)
        serializer = TripBudgetSerializer(data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        defaults = dict(serializer.validated_data)
        if not partial:
            defaults = {
                'total_budget_cents': 0,
                'category_limits_json': {},
                'note': '',
                **defaults,
            }
        with transaction.atomic():
            budget, created = TripBudget.objects.update_or_create(
                trip=trip, defaults=defaults,
            )
            payload = build_budget_payload(trip, budget)
        return Response(
            payload, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class TripExpenseListView(TripAccessMixin, APIView):
    def get(self, request, trip_id):
        trip = self.get_trip(request, trip_id)
        expenses = TripExpense.objects.filter(trip=trip).select_related('location')
        serializer = TripExpenseSerializer(
            expenses, many=True, context={'trip': trip},
        )
        return Response({
            'trip_id': str(trip.id),
            'count': len(serializer.data),
            'results': serializer.data,
        })

    def post(self, request, trip_id):
        trip = self.get_trip(request, trip_id, write=True)
        serializer = TripExpenseSerializer(data=request.data, context={'trip': trip})
        serializer.is_valid(raise_exception=True)
        expense = serializer.save(trip=trip)
        return Response(
            TripExpenseSerializer(expense, context={'trip': trip}).data,
            status=status.HTTP_201_CREATED,
        )


class TripExpenseDetailView(TripAccessMixin, APIView):
    def get_expense(self, request, trip_id, expense_id, *, write=False):
        trip = self.get_trip(request, trip_id, write=write)
        expense = get_object_or_404(TripExpense, pk=expense_id, trip=trip)
        return trip, expense

    def patch(self, request, trip_id, expense_id):
        trip, expense = self.get_expense(request, trip_id, expense_id, write=True)
        serializer = TripExpenseSerializer(
            expense, data=request.data, partial=True, context={'trip': trip},
        )
        serializer.is_valid(raise_exception=True)
        expense = serializer.save()
        return Response(TripExpenseSerializer(expense, context={'trip': trip}).data)

    def delete(self, request, trip_id, expense_id):
        _trip, expense = self.get_expense(request, trip_id, expense_id, write=True)
        expense.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
