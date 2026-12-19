"""User-owned China footprint visits.

A row represents one visit on one date.  Lit counts always use distinct targets,
while the rows remain available for visit-count and annual-travel statistics.
"""

from django.conf import settings
from django.db import models


class FootprintCheckIn(models.Model):
    class Kind(models.TextChoices):
        REGION = 'region', '行政区划'
        SCENIC = 'scenic', '景区'
        RAIL_LINE = 'rail_line', '高铁线路'
        NATIONAL_ROAD = 'national_road', '国道'

    class Source(models.TextChoices):
        AUTO = 'auto', '自动匹配'
        MANUAL = 'manual', '手动打卡'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='china_footprint_checkins',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    target_code = models.CharField(max_length=64)
    source = models.CharField(max_length=10, choices=Source.choices)
    visited_date = models.DateField()
    location = models.ForeignKey(
        'adventures.Location',
        on_delete=models.SET_NULL,
        related_name='china_footprint_checkins',
        null=True,
        blank=True,
    )
    note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-visited_date', '-id')
        indexes = (
            models.Index(
                fields=('user', 'kind', 'target_code'),
                name='china_footprint_target_idx',
            ),
            models.Index(fields=('user', 'visited_date'), name='china_footprint_date_idx'),
        )
        constraints = (
            models.UniqueConstraint(
                fields=('user', 'kind', 'target_code', 'visited_date', 'location'),
                nulls_distinct=False,
                name='china_footprint_unique_visit',
            ),
        )

    def __str__(self):
        return f'{self.user_id}:{self.kind}:{self.target_code}:{self.visited_date}'
