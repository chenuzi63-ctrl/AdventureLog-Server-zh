"""Idempotently import China regions, scenic spots and transport metadata."""

import json
from pathlib import Path

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from china_ext.regions.models import ChinaRegion
from china_ext.regions.services import make_wgs84_point
from china_ext.scenic.models import ScenicSpot
from china_ext.transport_catalog.services import load_transport_catalog

DATA_DIR = Path(__file__).resolve().parents[2] / 'data'


def _load_json(path):
    try:
        with path.open(encoding='utf-8') as source:
            return json.load(source)
    except FileNotFoundError as exc:
        raise CommandError(f'数据文件不存在：{path}') from exc
    except json.JSONDecodeError as exc:
        raise CommandError(f'JSON 格式错误：{path}: {exc}') from exc


def _seed_rows(filename, collection):
    payload = _load_json(DATA_DIR / filename)
    rows = payload.get(collection)
    if not isinstance(rows, list):
        raise CommandError(f'{filename} 缺少 {collection} 数组。')
    return rows


def _infer_level(adcode):
    if adcode.endswith('0000'):
        return ChinaRegion.Level.PROVINCE
    if adcode.endswith('00'):
        return ChinaRegion.Level.CITY
    return ChinaRegion.Level.DISTRICT


def _geojson_center(properties, geom, existing):
    value = properties.get('center') or properties.get('centroid')
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return make_wgs84_point(value[0], value[1])
    if properties.get('lon') is not None and properties.get('lat') is not None:
        return make_wgs84_point(properties['lon'], properties['lat'])
    if existing is not None:
        return existing.center
    center = geom.centroid
    center.srid = 4326
    return center


class Command(BaseCommand):
    help = '幂等导入中国行政区划、5A/4A 景区和高铁/国道核心静态数据。'

    def add_arguments(self, parser):
        parser.add_argument(
            '--regions-geojson',
            type=Path,
            help='可选的完整 WGS-84 GeoJSON；默认读取 china_ext/data/china_regions.geojson。',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        region_count = 0
        for row in _seed_rows('china_regions.json', 'regions'):
            ChinaRegion.objects.update_or_create(
                adcode=str(row['adcode']),
                defaults={
                    'name': row['name'],
                    'level': row['level'],
                    'parent_adcode': row.get('parent_adcode'),
                    'center': make_wgs84_point(row['lon'], row['lat']),
                },
            )
            region_count += 1

        scenic_count = 0
        for row in _seed_rows('scenic_spots.json', 'scenic_spots'):
            ScenicSpot.objects.update_or_create(
                code=row['code'],
                defaults={
                    'name': row['name'],
                    'level': row['level'],
                    'province_adcode': row['province_adcode'],
                    'city_adcode': row.get('city_adcode', ''),
                    'region_text': row.get('region_text', ''),
                    'location': make_wgs84_point(row['lon'], row['lat']),
                },
            )
            scenic_count += 1

        geojson_path = options['regions_geojson'] or DATA_DIR / 'china_regions.geojson'
        geometry_count = 0
        if geojson_path.exists():
            geometry_count = self._import_geojson(geojson_path)
        elif options['regions_geojson']:
            raise CommandError(f'GeoJSON 文件不存在：{geojson_path}')

        catalog = load_transport_catalog()
        self.stdout.write(self.style.SUCCESS(
            '导入完成：行政区划种子 {regions}，景区 {scenic}，多边形 {geometries}，'
            '高铁 {rail}，国道 {roads}。'.format(
                regions=region_count,
                scenic=scenic_count,
                geometries=geometry_count,
                rail=len(catalog['rail_lines']),
                roads=len(catalog['national_roads']),
            )
        ))

    def _import_geojson(self, path):
        payload = _load_json(path)
        features = payload.get('features')
        if payload.get('type') != 'FeatureCollection' or not isinstance(features, list):
            raise CommandError('行政区划 GeoJSON 必须是 FeatureCollection。')
        count = 0
        for feature in features:
            properties = feature.get('properties') or {}
            adcode = str(properties.get('adcode') or properties.get('code') or '').strip()
            if not adcode:
                raise CommandError('GeoJSON feature 缺少 properties.adcode。')
            raw_geometry = feature.get('geometry')
            if not raw_geometry:
                raise CommandError(f'{adcode} 缺少 geometry。')
            geom = GEOSGeometry(json.dumps(raw_geometry), srid=4326)
            if geom.geom_type == 'Polygon':
                geom = MultiPolygon(geom, srid=4326)
            if geom.geom_type != 'MultiPolygon':
                raise CommandError(f'{adcode} 的 geometry 必须是 Polygon 或 MultiPolygon。')
            if geom.empty or not geom.valid:
                raise CommandError(f'{adcode} 的几何拓扑无效：{geom.valid_reason}')
            geom.srid = 4326
            existing = ChinaRegion.objects.filter(adcode=adcode).first()
            level = properties.get('level') or (existing.level if existing else _infer_level(adcode))
            if level not in ChinaRegion.Level.values:
                raise CommandError(f'{adcode} 的 level 无效：{level}')
            name = properties.get('name') or (existing.name if existing else adcode)
            ChinaRegion.objects.update_or_create(
                adcode=adcode,
                defaults={
                    'name': name,
                    'level': level,
                    'parent_adcode': properties.get('parent_adcode')
                    or (existing.parent_adcode if existing else None),
                    'center': _geojson_center(properties, geom, existing),
                    'geom': geom,
                },
            )
            count += 1
        return count
