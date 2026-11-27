"""A navigable JSON tree: move through keys, fold/unfold, and copy keys, values or paths."""

from __future__ import annotations

import json
import re
from typing import Any

from rich.text import Text
from textual.binding import Binding
from textual.widgets import Tree
from textual.widgets.tree import TreeNode

from awsnav.formatting import to_json

# Path elements: str for object keys, int for array indexes.
Path = tuple[str | int, ...]

_LABEL_LIMIT = 160  # characters of a scalar shown in the tree; copying always takes the full value
_AUTO_EXPAND_NODES = 400  # documents up to this size open fully; larger ones open two levels
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def normalize(value: Any) -> Any:
    """Plain JSON types only (datetimes, bytes … become what ``to_json`` prints)."""
    return json.loads(to_json(value, indent=None))


def path_text(path: Path) -> str:
    """jq-style path: ``.Instances[0].Tags[1]."odd key"``."""
    out = ""
    for part in path:
        if isinstance(part, int):
            out += f"[{part}]"
        elif _IDENT.match(part):
            out += f".{part}"
        else:
            out += f".{json.dumps(part, ensure_ascii=False)}"
    return out or "."


def value_text(value: Any) -> str:
    """What gets copied for a value: strings raw, everything else as JSON."""
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return to_json(value)
    return json.dumps(value)


def _count(value: Any, limit: int) -> int:
    total = 0
    stack = [value]
    while stack and total <= limit:
        item = stack.pop()
        total += 1
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return total


def _scalar(value: Any) -> Text:
    if isinstance(value, str):
        shown = value.replace("\n", "⏎")
        if len(shown) > _LABEL_LIMIT:
            shown = shown[:_LABEL_LIMIT] + "…"
        return Text(json.dumps(shown, ensure_ascii=False), style="green")
    if isinstance(value, bool) or value is None:
        return Text(json.dumps(value), style="magenta")
    return Text(json.dumps(value), style="cyan")


def _label(key: str | int | None, value: Any) -> Text:
    label = Text()
    if isinstance(key, int):
        label.append(f"[{key}]", style="dim")
        label.append(" ")
    elif key is not None:
        label.append(key, style="bold #7aa2f7")
        label.append(": ")
    if isinstance(value, dict):
        label.append(f"{{{len(value)}}}" if value else "{}", style="dim")
    elif isinstance(value, list):
        label.append(f"[{len(value)}]" if value else "[]", style="dim")
    else:
        label.append_text(_scalar(value))
    return label


class JsonTree(Tree[Path]):
    """Each node's ``data`` is its path from the root; values are looked up from ``self.document``."""

    BINDINGS = [
        Binding("y", "copy_value", "Copy value"),
        Binding("Y", "copy_key", "Copy key"),
        Binding("p", "copy_path", "Copy path"),
        Binding("right", "expand", "Expand", show=False),
        Binding("left", "collapse", "Collapse / parent", show=False),
        Binding("e", "toggle_expand_all", "Expand/collapse all", show=False),
    ]

    def __init__(self, value: Any, *, id: str | None = None, classes: str | None = None) -> None:
        super().__init__("", data=(), id=id, classes=classes)
        self.guide_depth = 3
        self.document: Any = None
        self.set_document(value)

    # -- content --------------------------------------------------------
    def set_document(self, value: Any) -> None:
        self.document = normalize(value)
        self.clear()
        root = self.root
        root.data = ()
        root.set_label(_label(None, self.document))
        root.allow_expand = isinstance(self.document, (dict, list)) and bool(self.document)
        self._populate(root)
        if _count(self.document, _AUTO_EXPAND_NODES) <= _AUTO_EXPAND_NODES:
            self._populate_all(root)
            root.expand_all()
        else:
            root.expand()
            for child in root.children:
                if child.allow_expand:
                    self._populate(child)
                    child.expand()
        self.move_cursor(root)

    def value_at(self, path: Path) -> Any:
        value = self.document
        for part in path:
            value = value[part]
        return value

    def _populate(self, node: TreeNode[Path]) -> None:
        if node.children or not node.allow_expand:
            return
        path = node.data or ()
        value = self.value_at(path)
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, child in items:
            expandable = isinstance(child, (dict, list)) and bool(child)
            node.add(_label(key, child), data=(*path, key), allow_expand=expandable)

    def _populate_all(self, node: TreeNode[Path]) -> None:
        self._populate(node)
        for child in node.children:
            if child.allow_expand:
                self._populate_all(child)

    def on_tree_node_expanded(self, event: Tree.NodeExpanded[Path]) -> None:
        self._populate(event.node)

    def on_tree_node_selected(self, event: Tree.NodeSelected[Path]) -> None:
        """Enter on a long or multi-line string shows it in full."""
        path = event.node.data or ()
        value = self.value_at(path)
        if isinstance(value, str) and (len(value) > _LABEL_LIMIT or "\n" in value):
            from awsnav.ui.common import TextViewer

            self.app.push_screen(TextViewer(path_text(path), value, filename=str(path[-1]) if path else "", is_json=False))

    # -- copy -----------------------------------------------------------
    def _current(self) -> tuple[Path, Any] | None:
        node = self.cursor_node
        if node is None:
            return None
        path = node.data or ()
        return path, self.value_at(path)

    def _copy(self, text: str, what: str) -> None:
        self.app.copy_to_clipboard(text)
        preview = text if len(text) <= 60 and "\n" not in text else f"{len(text)} characters"
        self.notify(f"Copied {what}: {preview}")

    def action_copy_value(self) -> None:
        if (current := self._current()) is not None:
            path, value = current
            self._copy(value_text(value), "full JSON" if not path else "value")

    def action_copy_key(self) -> None:
        if (current := self._current()) is not None:
            path, _ = current
            if not path:
                self.notify("The root has no key; y copies the whole document.")
                return
            self._copy(str(path[-1]), "key")

    def action_copy_path(self) -> None:
        if (current := self._current()) is not None:
            self._copy(path_text(current[0]), "path")

    # -- folding --------------------------------------------------------
    def action_expand(self) -> None:
        node = self.cursor_node
        if node is None or not node.allow_expand:
            return
        if node.is_expanded and node.children:
            self.move_cursor(node.children[0])
        else:
            node.expand()

    def action_collapse(self) -> None:
        node = self.cursor_node
        if node is None:
            return
        if node.allow_expand and node.is_expanded:
            node.collapse()
        elif node.parent is not None:
            self.move_cursor(node.parent)

    def action_toggle_expand_all(self) -> None:
        node = self.cursor_node
        if node is None or not node.allow_expand:
            return
        if node.is_expanded:
            node.collapse_all()
        else:
            self._populate_all(node)
            node.expand_all()
