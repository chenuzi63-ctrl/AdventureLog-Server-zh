from django.db.models.signals import pre_delete
from django.dispatch import receiver

from adventures.models import Location
from .services import release_location_footprints


@receiver(pre_delete, sender=Location, dispatch_uid='china_ext_release_location_footprints')
def _release_location_footprints(sender, instance, **kwargs):
    release_location_footprints(instance)
