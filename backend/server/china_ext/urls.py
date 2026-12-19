"""China extension routes, mounted at ``/api/china/``."""

from django.urls import path

from .budgets.views import TripBudgetView, TripExpenseDetailView, TripExpenseListView
from .dashboard.views import HomeDashboardView
from .maps.views import MapReverseView, MapSearchView
from .trip_ext.views import TripExtensionBatchView, TripExtensionDetailView
from .views import health_check
from .weather.views import PackingTemplatesView, WeatherView

urlpatterns = [
    path('health/', health_check, name='china-health'),
    path('home-dashboard/', HomeDashboardView.as_view(), name='china-home-dashboard'),
    path('budgets/<uuid:trip_id>/', TripBudgetView.as_view(), name='china-trip-budget'),
    path(
        'budgets/<uuid:trip_id>/expenses/',
        TripExpenseListView.as_view(), name='china-trip-expenses',
    ),
    path(
        'budgets/<uuid:trip_id>/expenses/<int:expense_id>/',
        TripExpenseDetailView.as_view(), name='china-trip-expense-detail',
    ),
    path('map/search/', MapSearchView.as_view(), name='china-map-search'),
    path('map/reverse/', MapReverseView.as_view(), name='china-map-reverse'),
    path('weather/', WeatherView.as_view(), name='china-weather'),
    path('packing-templates/', PackingTemplatesView.as_view(), name='china-packing-templates'),
    path(
        'trip-ext/<str:kind>/', TripExtensionBatchView.as_view(),
        name='china-trip-ext-batch',
    ),
    path(
        'trip-ext/<str:kind>/<uuid:object_id>/', TripExtensionDetailView.as_view(),
        name='china-trip-ext-detail',
    ),
]
