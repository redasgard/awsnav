import datetime as dt

from awsnav.formatting import TAG_NAME_COLUMN, cell_value, choose_columns, format_cell, human_size, row_view, to_json


def test_row_view_uses_name_tag_and_state_name():
    item = {
        "InstanceId": "i-1",
        "State": {"Code": 16, "Name": "running"},
        "Tags": [{"Key": "Name", "Value": "web"}],
        "NetworkInterfaces": [{"x": 1}],
    }
    row = row_view(item)
    assert row[TAG_NAME_COLUMN] == "web"
    assert row["State"] == "running"
    assert "NetworkInterfaces" not in row


def test_choose_columns_prefers_identity_fields():
    rows = [row_view({"InstanceId": "i-1", "InstanceType": "t3.micro", "RootDeviceName": "/dev/xvda", "State": {"Name": "running"}, "Arn": "arn"})]
    cols = choose_columns(rows, nouns={"instance"})
    assert cols[:3] == ["InstanceId", "InstanceType", "State"]
    assert cols[-1] == "Arn"


def test_cell_values():
    assert cell_value(True) == "yes"
    assert cell_value(dt.datetime(2024, 1, 2, 3, 4, 5)) == "2024-01-02 03:04:05"
    assert cell_value(["a", "b"]) == "a, b"
    assert cell_value({"deep": {"x": 1}}) is None
    assert format_cell("x" * 100).endswith("…")


def test_to_json_handles_datetimes_and_bytes():
    out = to_json({"t": dt.datetime(2024, 1, 1), "b": b"hi"}, indent=None)
    assert out == '{"t": "2024-01-01T00:00:00", "b": "hi"}'


def test_human_size():
    assert human_size(10) == "10 B"
    assert human_size(2048) == "2.0 KiB"


def _lf_entry(resource, principal="arn:aws:iam::123456789012:role/Analyst"):
    return {
        "Principal": {"DataLakePrincipalIdentifier": principal},
        "Resource": resource,
        "Permissions": ["SELECT", "DESCRIBE"],
        "PermissionsWithGrantOption": [],
        "LastUpdated": dt.datetime(2024, 5, 6, 7, 8, 9),
        "LastUpdatedBy": "arn:aws:iam::123456789012:user/admin",
    }


def test_lakeformation_permissions_show_principal_database_and_table():
    rows = [
        row_view(_lf_entry({"Table": {"CatalogId": "1", "DatabaseName": "sales", "Name": "orders"}})),
        row_view(_lf_entry({"Database": {"CatalogId": "1", "Name": "sales"}}, principal="IAM_ALLOWED_PRINCIPALS")),
        row_view(_lf_entry({"Table": {"DatabaseName": "hr", "TableWildcard": {}}})),
        row_view(_lf_entry({"TableWithColumns": {"DatabaseName": "hr", "Name": "staff", "ColumnWildcard": {"ExcludedColumnNames": ["ssn"]}}})),
        row_view(_lf_entry({"DataLocation": {"ResourceArn": "arn:aws:s3:::lake"}})),
    ]
    cols = choose_columns(rows, nouns={"permission"})
    assert cols == ["Principal", "Database", "Table", "Resource", "Permissions", "LastUpdated"]
    assert "LastUpdatedBy" not in cols
    assert [(r["Principal"], r["Database"], r["Table"]) for r in rows[:4]] == [
        ("arn:aws:iam::123456789012:role/Analyst", "sales", "orders"),
        ("IAM_ALLOWED_PRINCIPALS", "sales", ""),
        ("arn:aws:iam::123456789012:role/Analyst", "hr", "*"),
        ("arn:aws:iam::123456789012:role/Analyst", "hr", "staff"),
    ]
    assert rows[3]["Resource"] == "columns: * except ssn"
    assert rows[4]["Resource"] == "location: arn:aws:s3:::lake"
    assert rows[0]["Permissions"] == "SELECT, DESCRIBE"


def test_row_view_collapses_union_members():
    # DataZone ListProjectMemberships: memberDetails is a user|group union.
    users = row_view({"designation": "PROJECT_OWNER", "memberDetails": {"user": {"userId": "u-1"}}})
    groups = row_view({"designation": "PROJECT_CONTRIBUTOR", "memberDetails": {"group": {"groupId": "g-1"}}})
    assert users == {"designation": "PROJECT_OWNER", "memberDetails": "user: u-1"}
    assert groups["memberDetails"] == "group: g-1"
    assert set(choose_columns([users, groups])) == {"designation", "memberDetails"}


def test_row_view_flattens_small_nested_structs():
    row = row_view({"Id": "x", "Placement": {"AvailabilityZone": "us-east-1a", "Tenancy": "default"}, "Big": {str(i): i for i in range(10)}})
    assert row["Placement.AvailabilityZone"] == "us-east-1a"
    assert row["Placement.Tenancy"] == "default"
    assert not any(k.startswith("Big") for k in row)
