"""Turning API responses into table rows and readable JSON."""

from __future__ import annotations

import datetime as _dt
import json
from typing import Any

MAX_COLUMNS = 8
MAX_CELL = 60
TAG_NAME_COLUMN = "Name (tag)"


def to_json(value: Any, indent: int | None = 2) -> str:
    return json.dumps(value, indent=indent, default=_json_default, ensure_ascii=False)


def _json_default(value: Any) -> Any:
    if isinstance(value, (_dt.datetime, _dt.date)):
        return value.isoformat()
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return f"<{len(value)} bytes>"
    if isinstance(value, set):
        return sorted(value, key=str)
    return str(value)


def tag_name(item: dict[str, Any]) -> str | None:
    """Value of the ``Name`` tag in EC2-style ``Tags: [{Key, Value}]`` lists."""
    for key in ("Tags", "tags", "TagList", "TagSet"):
        tags = item.get(key)
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, dict) and tag.get("Key") == "Name":
                    return str(tag.get("Value", ""))
        elif isinstance(tags, dict) and isinstance(tags.get("Name"), str):
            return tags["Name"]
    return None


def cell_value(value: Any) -> Any:
    """Collapse a value into something that fits in a table cell (``None`` if it doesn't)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (str, int, float)):
        return value
    if isinstance(value, _dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, _dt.date):
        return value.isoformat()
    if isinstance(value, dict):
        # EC2 ``State: {Code, Name}`` and similar small status objects.
        for key in ("Name", "Status", "State", "Value", "Code"):
            if key in value and isinstance(value[key], (str, int)) and len(value) <= 3:
                return value[key]
        return None
    if isinstance(value, list):
        if value and all(isinstance(v, (str, int)) for v in value):
            return ", ".join(str(v) for v in value)
        return None
    return None


def _column_score(key: str, nouns: set[str]) -> int:
    k = key.lower()
    if key == TAG_NAME_COLUMN:
        return 0
    if k in ("name", "title", "key", "alias", "id"):
        return 1
    if any(k in (n + "name", n + "id", n + "identifier") for n in nouns):
        return 1
    if any(k.startswith(n) and not k.endswith(("arn", "url")) for n in nouns if len(n) > 2):
        return 2
    if k in ("state", "status") or k.endswith(("state", "status")):
        return 3
    if k.endswith(("name", "identifier", "id")):
        return 4
    if k.endswith(("type", "class")) or k in ("size", "engine", "runtime", "version"):
        return 5
    if "creat" in k or "time" in k or "date" in k or "modified" in k:
        return 6
    if k.endswith(("arn", "url")):
        return 8
    return 7


class OrderedView(dict):
    """A row with a fixed column layout (``columns``), used instead of the column-scoring heuristic."""

    columns: tuple[str, ...] = ()


class LakeFormationPermissionView(OrderedView):
    columns = ("Principal", "Database", "Table", "Resource", "Permissions", "PermissionsWithGrantOption", "LastUpdated")


def _lf_tags(expr: Any) -> str:
    if not isinstance(expr, list):
        return ""
    return "; ".join(
        f"{t.get('TagKey', '')}={','.join(str(v) for v in t.get('TagValues') or [])}" for t in expr if isinstance(t, dict)
    )


def _lf_resource(resource: dict[str, Any]) -> tuple[str, str, str]:
    """(database, table, other) for a Lake Formation ``Resource`` union."""
    if isinstance(db := resource.get("Database"), dict):
        return str(db.get("Name", "")), "", ""
    for key in ("Table", "TableWithColumns"):
        if isinstance(tbl := resource.get(key), dict):
            table = "*" if "TableWildcard" in tbl else str(tbl.get("Name", ""))
            other = ""
            if isinstance(wild := tbl.get("ColumnWildcard"), dict):
                excluded = wild.get("ExcludedColumnNames") or []
                other = "columns: *" + (f" except {', '.join(excluded)}" if excluded else "")
            elif tbl.get("ColumnNames"):
                other = "columns: " + ", ".join(tbl["ColumnNames"])
            return str(tbl.get("DatabaseName", "")), table, other
    if isinstance(cells := resource.get("DataCellsFilter"), dict):
        return str(cells.get("DatabaseName", "")), str(cells.get("TableName", "")), f"cells filter: {cells.get('Name', '')}"
    if isinstance(loc := resource.get("DataLocation"), dict):
        return "", "", f"location: {loc.get('ResourceArn', '')}"
    if isinstance(tag := resource.get("LFTag"), dict):
        return "", "", f"LF-tag: {_lf_tags([tag])}"
    if isinstance(policy := resource.get("LFTagPolicy"), dict):
        return "", "", f"LF-tag policy ({policy.get('ResourceType', '')}): {_lf_tags(policy.get('Expression'))}"
    if "Catalog" in resource:
        return "", "", "catalog"
    return "", "", ", ".join(resource)


def _lakeformation_permission_view(item: dict[str, Any]) -> LakeFormationPermissionView | None:
    """Row for a Lake Formation ``PrincipalResourcePermissions`` entry (ListPermissions and friends)."""
    principal, resource = item.get("Principal"), item.get("Resource")
    if not (isinstance(principal, dict) and "DataLakePrincipalIdentifier" in principal and isinstance(resource, dict)):
        return None
    database, table, other = _lf_resource(resource)
    row = LakeFormationPermissionView(Principal=str(principal["DataLakePrincipalIdentifier"]), Database=database, Table=table)
    if other:
        row["Resource"] = other
    for key in ("Permissions", "PermissionsWithGrantOption", "LastUpdated"):
        if (cell := cell_value(item.get(key))) is not None:
            row[key] = cell
    return row


def row_view(item: Any) -> dict[str, Any]:
    """Flat dict of displayable cells for an item."""
    if not isinstance(item, dict):
        return {"Value": cell_value(item) if cell_value(item) is not None else str(item)}
    if (preset := _lakeformation_permission_view(item)) is not None:
        return preset
    row: dict[str, Any] = {}
    name = tag_name(item)
    if name is not None and "Name" not in item:
        row[TAG_NAME_COLUMN] = name
    for key, value in item.items():
        _add_cells(row, key, value, NESTED_DEPTH)
    return row


NESTED_DEPTH = 2  # how many levels of nested structs become dotted columns
NESTED_MAX_KEYS = 6  # bigger nested objects are left to the detail view


def _union_cell(value: dict[str, Any]) -> str | None:
    """``{"user": {"userId": "u1"}}`` → ``"user: u1"``: an AWS union whose member holds one scalar."""
    if len(value) != 1:
        return None
    (member, inner), = value.items()
    if isinstance(inner, dict) and len(inner) == 1:
        inner = next(iter(inner.values()))
    cell = cell_value(inner)
    return f"{member}: {cell}" if cell is not None and not isinstance(inner, (dict, list)) else None


def _add_cells(row: dict[str, Any], key: str, value: Any, depth: int) -> None:
    """Add ``value`` as one cell, or, for a small nested struct, as ``key.sub`` cells."""
    cell = cell_value(value)
    if cell is not None:
        row[key] = cell
        return
    if not isinstance(value, dict) or depth <= 0:
        return
    if (union := _union_cell(value)) is not None:
        row[key] = union
        return
    if len(value) > NESTED_MAX_KEYS:
        return
    for sub, sub_value in value.items():
        _add_cells(row, f"{key}.{sub}", sub_value, depth - 1)


def choose_columns(rows: list[dict[str, Any]], max_columns: int = MAX_COLUMNS, nouns: set[str] | None = None) -> list[str]:
    """Pick the most useful columns; ``nouns`` (e.g. ``{"instance"}``) boost the resource's own fields."""
    nouns = {n for n in (nouns or set()) if n}
    counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for row in rows[:100]:
        for key in row:
            counts[key] = counts.get(key, 0) + 1
            first_seen.setdefault(key, len(first_seen))
    if not counts:
        return []
    if rows and all(type(row) is type(rows[0]) for row in rows[:100]) and isinstance(rows[0], OrderedView):
        # Fixed layout: keep the view's own order, and a column even if only a few rows use it.
        order = rows[0].columns
        return sorted(counts, key=lambda k: (order.index(k) if k in order else len(order), first_seen[k]))[:max_columns]
    sample = min(len(rows), 100)
    keys = [k for k in counts if counts[k] * 4 >= sample] or list(counts)
    keys.sort(key=lambda k: (_column_score(k, nouns), first_seen[k]))
    return keys[:max_columns]


def format_cell(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if len(text) > MAX_CELL:
        text = text[: MAX_CELL - 1] + "…"
    return text


def human_size(num: int | None) -> str:
    if num is None:
        return ""
    size = float(num)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return str(num)
