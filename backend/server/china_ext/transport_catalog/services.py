"""Read-only access to the bundled high-speed rail and national-road catalogue."""

import json
from functools import lru_cache
from pathlib import Path

CATALOGUE_PATH = Path(__file__).resolve().parent.parent / 'data' / 'transport_catalog.json'
KIND_TO_COLLECTION = {
    'rail_line': 'rail_lines',
    'national_road': 'national_roads',
}


@lru_cache(maxsize=1)
def load_transport_catalog():
    with CATALOGUE_PATH.open(encoding='utf-8') as source:
        payload = json.load(source)
    for collection in KIND_TO_COLLECTION.values():
        rows = payload.get(collection)
        if not isinstance(rows, list):
            raise ValueError(f'transport_catalog.json 缺少 {collection} 数组。')
        codes = [row.get('code') for row in rows if isinstance(row, dict)]
        if len(codes) != len(set(codes)) or any(not code for code in codes):
            raise ValueError(f'{collection} 存在空 code 或重复 code。')
    return payload


def transport_entries(kind):
    try:
        collection = KIND_TO_COLLECTION[kind]
    except KeyError as exc:
        raise ValueError('kind 仅支持 rail_line 或 national_road。') from exc
    return load_transport_catalog()[collection]


def transport_target_exists(kind, code):
    return any(row['code'] == code for row in transport_entries(kind))
