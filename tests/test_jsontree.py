"""The navigable JSON tree used for resource details and raw responses."""

from awsnav.ui.jsontree import path_text, value_text


def test_path_text_is_jq_style():
    assert path_text(()) == "."
    assert path_text(("Tags", 0, "Value")) == ".Tags[0].Value"
    assert path_text(("odd key", "a.b")) == '."odd key"."a.b"'


def test_value_text_copies_strings_raw_and_containers_as_json():
    assert value_text("abc") == "abc"
    assert value_text(3) == "3"
    assert value_text(None) == "null"
    assert value_text({"a": [1]}) == '{\n  "a": [\n    1\n  ]\n}'
