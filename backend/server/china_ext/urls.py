"""China extension routes, mounted at ``/api/china/``."""

from django.urls import path

from .budgets.views import TripBudgetView, TripExpenseDetailView, TripExpenseListView
from .dashboard.views import HomeDashboardView
from .footprints.views import (
    FootprintAnnualReportView,
    FootprintCheckInDetailView,
    FootprintCheckInView,
    FootprintSummaryView,
    ScenicFootprintListView,
    TransportFootprintListView,
)
from .maps.views import MapReverseView, MapSearchView
from .trip_ext.views import CollectionTripExtensionsView, TripExtensionBatchView, TripExtensionDetailView
from .views import health_check
from .weather.views import PackingTemplatesView, WeatherView

urlpatterns = [
    path('health/', health_check, name='china-health'),
    path('home-dashboard/', HomeDashboardView.as_view(), name='china-home-dashboard'),
    path(
        'footprints/summary/', FootprintSummaryView.as_view(),
        name='china-footprint-summary',
    ),
    path(
        'footprints/scenic/', ScenicFootprintListView.as_view(),
        name='china-footprint-scenic',
    ),
    path(
        'footprints/transport/', TransportFootprintListView.as_view(),
        name='china-footprint-transport',
    ),
    path(
        'footprints/check-in/', FootprintCheckInView.as_view(),
        name='china-footprint-check-in',
    ),
    path(
        'footprints/check-in/<int:checkin_id>/', FootprintCheckInDetailView.as_view(),
        name='china-footprint-check-in-detail',
    ),
    path(
        'footprints/annual-report/', FootprintAnnualReportView.as_view(),
        name='china-footprint-annual-report',
    ),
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
        'collections/<uuid:collection_id>/trip-ext/', CollectionTripExtensionsView.as_view(),
        name='china-collection-trip-extensions',
    ),
    path(
        'trip-ext/<str:kind>/', TripExtensionBatchView.as_view(),
        name='china-trip-ext-batch',
    ),
    path(
        'trip-ext/<str:kind>/<uuid:object_id>/', TripExtensionDetailView.as_view(),
        name='china-trip-ext-detail',
    ),
]
