"""Concrete models owned by the China extension app."""

from .budgets.models import TripBudget, TripExpense
from .footprints.models import FootprintCheckIn
from .regions.models import ChinaRegion
from .scenic.models import ScenicSpot
from .trip_ext.models import LocationExtension, LodgingExtension, TransportationExtension

__all__ = [
    'LocationExtension', 'LodgingExtension', 'TransportationExtension',
    'TripBudget', 'TripExpense',
    'ChinaRegion', 'ScenicSpot', 'FootprintCheckIn',
]
