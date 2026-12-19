"""Backfill automatic region footprints from official WGS-84 Locations."""

from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.db.models import Prefetch
from django.utils import timezone

from adventures.models import Location, Visit
from china_ext.footprints.models import FootprintCheckIn
from china_ext.regions.services import match_regions_by_point

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')


def _visited_date(location):
    starts = [
        visit.start_date for visit in location.visits.all()
        if visit.start_date is not None
    ]
    value = min(starts) if starts else location.created_at
    if value is None:
        value = timezone.now()
    if timezone.is_naive(value):
        value = timezone.make_aware(value, SHANGHAI_TZ)
    return timezone.localtime(value, SHANGHAI_TZ).date()


class Command(BaseCommand):
    help = '扫描历史有坐标的官方 Location，并幂等回填用户省/市/区县足迹。'

    def add_arguments(self, parser):
        parser.add_argument('--batch-size', type=int, default=500)
        parser.add_argument('--username', help='仅回填指定官方用户名。')

    def handle(self, *args, **options):
        batch_size = options['batch_size']
        if batch_size < 1:
            self.stderr.write(self.style.ERROR('batch-size 必须大于 0。'))
            return
        visits = Visit.objects.filter(start_date__isnull=False).order_by('start_date')
        locations = Location.objects.filter(coordinates__isnull=False).select_related(
            'user',
        ).prefetch_related(Prefetch('visits', queryset=visits)).order_by('id')
        if options['username']:
            locations = locations.filter(user__username=options['username'])

        scanned = 0
        created = 0
        existing = 0
        unmatched = 0
        for location in locations.iterator(chunk_size=batch_size):
            scanned += 1
            coordinates = location.coordinates
            regions = match_regions_by_point(coordinates.x, coordinates.y)
            visited_date = _visited_date(location)
            for region in regions.values():
                if region is None:
                    unmatched += 1
                    continue
                _checkin, was_created = FootprintCheckIn.objects.get_or_create(
                    user=location.user,
                    kind=FootprintCheckIn.Kind.REGION,
                    target_code=region.adcode,
                    source=FootprintCheckIn.Source.AUTO,
                    visited_date=visited_date,
                    location=location,
                    defaults={'note': ''},
                )
                if was_created:
                    created += 1
                else:
                    existing += 1

        self.stdout.write(self.style.SUCCESS(
            f'回填完成：扫描 {scanned}，新增 {created}，已存在 {existing}，未匹配层级 {unmatched}。'
        ))
