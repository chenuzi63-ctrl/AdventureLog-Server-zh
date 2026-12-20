#!/usr/bin/env python3
"""使用 Python 标准库校验国内静态 JSON 数据。"""

import hashlib
import json
import math
import sys
from pathlib import Path

REQUIRED_META_FIELDS = ("source", "version", "updated_at", "license")
REQUIRED_REGION_META_FIELDS = REQUIRED_META_FIELDS + (
    "name", "source_url", "crs", "checksum_sha256",
)
SCENIC_TEXT_FIELDS = (
    "code", "name", "level", "province_adcode", "city_adcode", "region_text",
)
ORIGINAL_SCENIC_CODES = frozenset({
    "SC_5A_GUGONG", "SC_5A_JIUZHAIGOU", "SC_5A_HUANGSHAN",
    "SC_4A_WUHOUCI", "SC_4A_DUFU",
})
MAINLAND_PROVINCE_ADCODES = frozenset({
    "110000", "120000", "130000", "140000", "150000", "210000", "220000",
    "230000", "310000", "320000", "330000", "340000", "350000", "360000",
    "370000", "410000", "420000", "430000", "440000", "450000", "460000",
    "500000", "510000", "520000", "530000", "540000", "610000", "620000",
    "630000", "640000", "650000",
})
PROVINCE_ADCODES = MAINLAND_PROVINCE_ADCODES | {
    "710000", "810000", "820000",
}
REQUIRED_YUNNAN_SCENIC_NAMES = (
    "石林", "丽江古城", "玉龙雪山", "崇圣寺三塔", "西双版纳热带植物园",
    "普达措", "火山热海",
)


def is_nonblank_string(value):
    return isinstance(value, str) and bool(value.strip())


def load_json(path, errors):
    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        errors.append("缺少文件：{}".format(path.name))
        return None
    except json.JSONDecodeError as exc:
        errors.append(
            "{} JSON 格式错误：第 {} 行第 {} 列，{}".format(
                path.name, exc.lineno, exc.colno, exc.msg
            )
        )
        return None
    except OSError as exc:
        errors.append("{} 读取失败：{}".format(path.name, exc))
        return None

    if not isinstance(data, dict):
        errors.append("{} 顶层必须是 JSON 对象".format(path.name))
        return None
    return data


def validate_meta(data, file_label, errors):
    meta = data.get("meta")
    if not isinstance(meta, dict):
        errors.append("{} 缺少对象字段 meta".format(file_label))
        return

    for field in REQUIRED_META_FIELDS:
        if not is_nonblank_string(meta.get(field)):
            errors.append("{} meta.{} 必须是非空字符串".format(file_label, field))


def validate_text_fields(record, fields, location, errors):
    for field in fields:
        if not is_nonblank_string(record.get(field)):
            errors.append("{} 的 {} 必须是非空字符串".format(location, field))


def is_finite_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def validate_adcode(value, field, location, errors):
    if not is_nonblank_string(value):
        return
    if len(value) != 6 or not value.isdigit():
        errors.append("{} 的 {} 必须是 6 位数字：{}".format(location, field, value))


def validate_scenic(data, errors):
    if data is None:
        return 0, 0, 0

    label = "scenic_spots.json"
    validate_meta(data, label, errors)
    meta = data.get("meta")
    if isinstance(meta, dict) and meta.get("crs") != "WGS84":
        errors.append("{} meta.crs 必须是 WGS84".format(label))

    rows = data.get("scenic_spots")
    if not isinstance(rows, list):
        errors.append("{} scenic_spots 必须是数组".format(label))
        return 0, 0, 0

    seen_codes = set()
    provinces_5a = set()
    yunnan_names = []
    scenic_5a_count = 0
    for index, row in enumerate(rows):
        location = "{} scenic_spots[{}]".format(label, index)
        if not isinstance(row, dict):
            errors.append("{} 必须是对象".format(location))
            continue

        validate_text_fields(row, SCENIC_TEXT_FIELDS, location, errors)
        code = row.get("code")
        if is_nonblank_string(code):
            if code in seen_codes:
                errors.append("{} 景区 code 重复：{}".format(label, code))
            seen_codes.add(code)

        level = row.get("level")
        if is_nonblank_string(level) and level not in {"4A", "5A"}:
            errors.append("{} 的 level 仅允许 4A 或 5A".format(location))

        province_adcode = row.get("province_adcode")
        city_adcode = row.get("city_adcode")
        validate_adcode(province_adcode, "province_adcode", location, errors)
        validate_adcode(city_adcode, "city_adcode", location, errors)
        if (
            is_nonblank_string(province_adcode)
            and len(province_adcode) == 6
            and province_adcode not in MAINLAND_PROVINCE_ADCODES
        ):
            errors.append("{} 的省级 adcode 无效：{}".format(location, province_adcode))
        if (
            is_nonblank_string(province_adcode)
            and is_nonblank_string(city_adcode)
            and len(province_adcode) == 6
            and len(city_adcode) == 6
            and province_adcode[:2] != city_adcode[:2]
        ):
            errors.append("{} 的省市 adcode 前缀不一致".format(location))

        lon = row.get("lon")
        lat = row.get("lat")
        if not is_finite_number(lon) or not 73.5 <= lon <= 135.1:
            errors.append("{} 的 lon 非法：{}".format(location, lon))
        if not is_finite_number(lat) or not 18.1 <= lat <= 53.6:
            errors.append("{} 的 lat 非法：{}".format(location, lat))

        if level == "5A":
            scenic_5a_count += 1
            provinces_5a.add(province_adcode)
            if province_adcode == "530000":
                yunnan_names.append(row.get("name") or "")

    missing_seed_codes = ORIGINAL_SCENIC_CODES - seen_codes
    if missing_seed_codes:
        errors.append("{} 缺少既有种子 code：{}".format(
            label, ", ".join(sorted(missing_seed_codes)),
        ))
    if scenic_5a_count < 150:
        errors.append("5A 景区至少需要 150 条，当前为 {}".format(scenic_5a_count))
    missing_provinces = MAINLAND_PROVINCE_ADCODES - provinces_5a
    if missing_provinces:
        errors.append("5A 景区缺少省级覆盖：{}".format(
            ", ".join(sorted(missing_provinces)),
        ))
    for required_name in REQUIRED_YUNNAN_SCENIC_NAMES:
        if not any(required_name in name for name in yunnan_names):
            errors.append("云南省缺少重点 5A 景区：{}".format(required_name))

    return len(rows), scenic_5a_count, len(provinces_5a)


def validate_packing(data, errors):
    if data is None:
        return 0, 0

    label = "packing_templates.json"
    validate_meta(data, label, errors)
    templates = data.get("templates")
    if not isinstance(templates, list):
        errors.append("{} templates 必须是数组".format(label))
        return 0, 0

    if len(templates) < 6:
        errors.append("{} 至少需要 6 个模板，当前为 {}".format(label, len(templates)))

    seen_ids = set()
    item_total = 0
    for index, template in enumerate(templates):
        location = "{} templates[{}]".format(label, index)
        if not isinstance(template, dict):
            errors.append("{} 必须是对象".format(location))
            continue

        validate_text_fields(template, ("id", "name", "category"), location, errors)
        template_id = template.get("id")
        if is_nonblank_string(template_id):
            if template_id in seen_ids:
                errors.append("{} 模板 id 重复：{}".format(label, template_id))
            seen_ids.add(template_id)

        items = template.get("items")
        if not isinstance(items, list):
            errors.append("{} items 必须是数组".format(location))
            continue
        if not items:
            errors.append("{} items 不能为空数组".format(location))

        item_total += len(items)
        seen_items = set()
        for item_index, item in enumerate(items):
            if not is_nonblank_string(item):
                errors.append(
                    "{} items[{}] 必须是非空字符串".format(location, item_index)
                )
                continue
            if item in seen_items:
                errors.append("{} 存在重复清单条目：{}".format(location, item))
            seen_items.add(item)

    return len(templates), item_total


def validate_route_entries(entries, fields, collection_name, errors, global_codes):
    if not isinstance(entries, list):
        errors.append("transport_catalog.json {} 必须是数组".format(collection_name))
        return

    local_codes = set()
    for index, entry in enumerate(entries):
        location = "transport_catalog.json {}[{}]".format(collection_name, index)
        if not isinstance(entry, dict):
            errors.append("{} 必须是对象".format(location))
            continue

        validate_text_fields(entry, fields, location, errors)
        code = entry.get("code")
        if not is_nonblank_string(code):
            continue
        if code in local_codes:
            errors.append("{} 内线路 code 重复：{}".format(collection_name, code))
        local_codes.add(code)
        if code in global_codes:
            errors.append(
                "线路 code 跨目录重复：{}（{} 与 {}）".format(
                    code, global_codes[code], collection_name
                )
            )
        else:
            global_codes[code] = collection_name


def validate_transport(data, errors):
    if data is None:
        return 0, 0

    label = "transport_catalog.json"
    validate_meta(data, label, errors)
    rail_lines = data.get("rail_lines")
    national_roads = data.get("national_roads")
    global_codes = {}

    validate_route_entries(
        rail_lines,
        ("code", "name", "start_city", "end_city"),
        "rail_lines",
        errors,
        global_codes,
    )
    validate_route_entries(
        national_roads,
        ("code", "name", "region_hint"),
        "national_roads",
        errors,
        global_codes,
    )

    rail_count = len(rail_lines) if isinstance(rail_lines, list) else 0
    road_count = len(national_roads) if isinstance(national_roads, list) else 0
    if not 25 <= rail_count <= 40:
        errors.append("铁路线路数应为 25–40，当前为 {}".format(rail_count))
    if not 20 <= road_count <= 30:
        errors.append("国道数应为 20–30，当前为 {}".format(road_count))

    if isinstance(national_roads, list):
        for index, road in enumerate(national_roads):
            if not isinstance(road, dict):
                continue
            code = road.get("code")
            if is_nonblank_string(code) and (
                len(code) != 4
                or not code.startswith("G")
                or not code[1:].isdigit()
            ):
                errors.append(
                    "transport_catalog.json national_roads[{}] 国道编号格式无效：{}".format(
                        index, code
                    )
                )

    return rail_count, road_count


def validate_region_position(position, location, errors):
    if not isinstance(position, list) or len(position) < 2:
        errors.append("{} 必须是 [lon, lat] 坐标数组".format(location))
        return False
    lon, lat = position[:2]
    if not is_finite_number(lon) or not -180 <= lon <= 180:
        errors.append("{} 的 WGS-84 经度非法：{}".format(location, lon))
        return False
    if not is_finite_number(lat) or not -90 <= lat <= 90:
        errors.append("{} 的 WGS-84 纬度非法：{}".format(location, lat))
        return False
    return True


def validate_region_ring(ring, location, errors):
    if not isinstance(ring, list) or len(ring) < 4:
        errors.append("{} 必须是至少含 4 个坐标的闭合环".format(location))
        return
    positions_valid = True
    for index, position in enumerate(ring):
        positions_valid = validate_region_position(
            position, "{}[{}]".format(location, index), errors,
        ) and positions_valid
    if positions_valid and ring[0][:2] != ring[-1][:2]:
        errors.append("{} 未闭合".format(location))


def validate_region_polygon(polygon, location, errors):
    if not isinstance(polygon, list) or not polygon:
        errors.append("{} 必须是非空环数组".format(location))
        return
    for index, ring in enumerate(polygon):
        validate_region_ring(ring, "{} ring[{}]".format(location, index), errors)


def validate_region_polygons(data, errors):
    """Validate the bundled 34-province WGS-84 GeoJSON using only the stdlib."""
    if data is None:
        return 0

    label = "china_regions.geojson"
    features = data.get("features")
    if data.get("type") != "FeatureCollection" or not isinstance(features, list):
        errors.append("{} 必须是包含 features 数组的 FeatureCollection".format(label))
        return 0

    seen_adcodes = set()
    for index, feature in enumerate(features):
        location = "{} features[{}]".format(label, index)
        if not isinstance(feature, dict):
            errors.append("{} 必须是对象".format(location))
            continue
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            errors.append("{} 缺少对象字段 properties".format(location))
            continue
        validate_text_fields(properties, ("adcode", "name", "level"), location, errors)
        adcode = properties.get("adcode")
        validate_adcode(adcode, "adcode", location, errors)
        if properties.get("level") != "province":
            errors.append("{} 的 level 必须是 province".format(location))
        if is_nonblank_string(adcode):
            if adcode in seen_adcodes:
                errors.append("{} 省级 adcode 重复：{}".format(label, adcode))
            seen_adcodes.add(adcode)
        if "center" in properties:
            validate_region_position(
                properties["center"], "{} properties.center".format(location), errors,
            )

        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            errors.append("{} 缺少对象字段 geometry".format(location))
            continue
        geometry_type = geometry.get("type")
        coordinates = geometry.get("coordinates")
        if geometry_type == "Polygon":
            validate_region_polygon(
                coordinates, "{} geometry".format(location), errors,
            )
        elif geometry_type == "MultiPolygon":
            if not isinstance(coordinates, list) or not coordinates:
                errors.append("{} geometry.coordinates 必须是非空数组".format(location))
                continue
            for polygon_index, polygon in enumerate(coordinates):
                validate_region_polygon(
                    polygon,
                    "{} geometry polygon[{}]".format(location, polygon_index),
                    errors,
                )
        else:
            errors.append("{} geometry 必须是 Polygon 或 MultiPolygon".format(location))

    missing = PROVINCE_ADCODES - seen_adcodes
    unexpected = seen_adcodes - PROVINCE_ADCODES
    if missing:
        errors.append("{} 缺少省级覆盖：{}".format(label, ", ".join(sorted(missing))))
    if unexpected:
        errors.append("{} 含未知省级 adcode：{}".format(
            label, ", ".join(sorted(unexpected)),
        ))
    if len(features) != 34:
        errors.append("{} 应包含 34 个省级 feature，当前为 {}".format(label, len(features)))
    return len(features)


def validate_region_polygon_meta(data, dataset_path, errors):
    if data is None:
        return
    label = "china_regions.geojson.meta.json"
    for field in REQUIRED_REGION_META_FIELDS:
        if not is_nonblank_string(data.get(field)):
            errors.append("{} {} 必须是非空字符串".format(label, field))
    if data.get("crs") != "WGS84":
        errors.append("{} crs 必须是 WGS84".format(label))
    checksum = data.get("checksum_sha256")
    if is_nonblank_string(checksum):
        try:
            actual = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
        except OSError as exc:
            errors.append("{} 无法读取数据文件：{}".format(label, exc))
        else:
            if checksum != actual:
                errors.append("{} checksum_sha256 与数据文件不匹配".format(label))


def main():
    base_dir = Path(__file__).resolve().parent
    errors = []
    packing = load_json(base_dir / "packing_templates.json", errors)
    scenic = load_json(base_dir / "scenic_spots.json", errors)
    transport = load_json(base_dir / "transport_catalog.json", errors)
    region_geojson_path = base_dir / "china_regions.geojson"
    region_polygons = load_json(region_geojson_path, errors)
    region_polygon_meta = load_json(
        base_dir / "china_regions.geojson.meta.json", errors,
    )

    template_count, item_total = validate_packing(packing, errors)
    scenic_count, scenic_5a_count, scenic_province_count = validate_scenic(scenic, errors)
    rail_count, road_count = validate_transport(transport, errors)
    region_polygon_count = validate_region_polygons(region_polygons, errors)
    validate_region_polygon_meta(region_polygon_meta, region_geojson_path, errors)

    print("========== 静态数据校验摘要 ==========")
    print("模板数：{}".format(template_count))
    print("清单条目总数：{}".format(item_total))
    print("景区总数：{}".format(scenic_count))
    print("5A 景区数：{}".format(scenic_5a_count))
    print("5A 省级覆盖数：{}".format(scenic_province_count))
    print("省界多边形数：{}".format(region_polygon_count))
    print("高铁线路数：{}".format(rail_count))
    print("国道数：{}".format(road_count))
    print("错误数：{}".format(len(errors)))
    if errors:
        for number, error in enumerate(errors, start=1):
            print("错误 {}：{}".format(number, error))
    print("结果：{}".format("FAIL" if errors else "PASS"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
