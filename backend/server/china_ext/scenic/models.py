"""Curated 5A/4A scenic spots with WGS-84 coordinates."""

from django.contrib.gis.db import models


class ScenicSpot(models.Model):
    class Level(models.TextChoices):
        AAAAA = '5A', '5A'
        AAAA = '4A', '4A'

    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=200)
    level = models.CharField(max_length=2, choices=Level.choices)
    province_adcode = models.CharField(max_length=12)
    city_adcode = models.CharField(max_length=12, blank=True, default='')
    region_text = models.CharField(max_length=200, blank=True, default='')
    location = models.PointField(srid=4326)

    class Meta:
        ordering = ('province_adcode', 'level', 'code')
        indexes = (
            models.Index(fields=('level', 'province_adcode'), name='china_scenic_level_province'),
        )

    def __str__(self):
        return f'{self.name} ({self.level})'
