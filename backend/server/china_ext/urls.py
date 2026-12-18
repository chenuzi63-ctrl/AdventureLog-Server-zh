"""China extension routes, mounted at ``/api/china/``."""

from django.urls import path

from .views import health_check

urlpatterns = [
    path('health/', health_check, name='china-health'),
]
