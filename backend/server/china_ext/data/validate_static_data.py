#!/usr/bin/env python3
"""使用 Python 标准库校验国内静态 JSON 数据。"""

import json
import sys
from pathlib import Path

REQUIRED_META_FIELDS = ("source", "version", "updated_at", "license")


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


def main():
    base_dir = Path(__file__).resolve().parent
    errors = []
    packing = load_json(base_dir / "packing_templates.json", errors)
    transport = load_json(base_dir / "transport_catalog.json", errors)

    template_count, item_total = validate_packing(packing, errors)
    rail_count, road_count = validate_transport(transport, errors)

    print("========== 静态数据校验摘要 ==========")
    print("模板数：{}".format(template_count))
    print("清单条目总数：{}".format(item_total))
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
