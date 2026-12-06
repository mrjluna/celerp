# Connector settings draw their icons with icon(), never emoji (GEN-035).
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fasthtml.common import to_xml

from ui.components.icons import icon_names

_EMOJI = re.compile("[☀-✖✘-➿\U0001f000-\U0001faff]")  # U+2717 is a plain error mark in flash text
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("cid", ["shopify", "woocommerce", "quickbooks", "xero", "celerp", "an-unknown-connector"])
def test_every_connector_gets_an_svg_icon(cid):
    from ui.routes.settings_connectors import _connector_icon
    html = to_xml(_connector_icon(cid))
    assert html.startswith("<svg") and not _EMOJI.search(html)


def test_connector_icon_names_exist():
    from ui.routes.settings_connectors import _CONNECTOR_ICONS, _GENERIC_CONNECTOR_ICON
    assert {*_CONNECTOR_ICONS.values(), _GENERIC_CONNECTOR_ICON} <= set(icon_names())


@pytest.mark.parametrize("path", ["ui/routes/settings_connectors.py", "default_modules/celerp-manufacturing/__init__.py",
                                  "default_modules/celerp-fixed-assets/__init__.py", "default_modules/celerp-labels/__init__.py"])
def test_no_emoji_icons_left(path):
    assert not _EMOJI.search((ROOT / path).read_text(encoding="utf-8"))


def test_module_nav_icons_are_icon_names():
    import ast
    names = set(icon_names())
    for path in ("celerp-manufacturing", "celerp-fixed-assets", "celerp-labels"):
        tree = ast.parse((ROOT / "default_modules" / path / "__init__.py").read_text(encoding="utf-8"))
        icons = [n.values[i].value for n in ast.walk(tree) if isinstance(n, ast.Dict)
                 for i, k in enumerate(n.keys) if isinstance(k, ast.Constant) and k.value == "icon"]
        assert icons and set(icons) <= names, (path, icons)
