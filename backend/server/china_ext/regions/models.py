"""China administrative regions stored exclusively in WGS-84."""

from django.contrib.gis.db import models


class ChinaRegion(models.Model):
    class Level(models.TextChoices):
        PROVINCE = 'province', '省级'
        CITY = 'city', '市级'
        DISTRICT = 'district', '区县级'

    adcode = models.CharField(max_length=12, primary_key=True)
    name = models.CharField(max_length=100)
    level = models.CharField(max_length=16, choices=Level.choices)
    parent_adcode = models.CharField(max_length=12, blank=True, null=True)
    center = models.PointField(srid=4326)
    geom = models.MultiPolygonField(srid=4326, null=True, blank=True)

    class Meta:
        ordering = ('adcode',)
        indexes = (
            models.Index(fields=('level', 'parent_adcode'), name='china_region_level_parent'),
        )

    def __str__(self):
        return f'{self.name} ({self.adcode})'
