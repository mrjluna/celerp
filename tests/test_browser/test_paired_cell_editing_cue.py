# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""The inventory table's quantity cell looks editable and reacts as a whole.

An editable quantity and unit are underlined at rest and carry the editing hint. A double-click
on the unused space of the cell or on the figure opens the quantity editor; one on the unit opens
only the unit editor. A row the role may not edit shows plain values and opens nothing.
"""
from __future__ import annotations

import uuid

import httpx
import pytest
from playwright.sync_api import expect

from .conftest import clear_session_registry, css_class, set_session_cookies
from .inline_edit import settled

pytestmark = pytest.mark.browser

EDITING = 'td.cell--editing[data-col="quantity"]'
HINT = "Double-click to edit"


def _item(api, sku: str) -> str:
    r = api.post("/items", json={"sku": sku, "name": "Cue Widget", "sell_by": "piece",
                                 "quantity": 4, "cost_price": 15.0})
    assert r.status_code == 200, r.text
    r2 = api.post("/items/bulk/make-available", json={"entity_ids": [r.json()["id"]]})
    assert r2.status_code == 200, r2.text
    return r.json()["id"]


def _qty_cell(page, ui_server, sku: str):
    page.goto(f"{ui_server}/inventory?q={sku}", wait_until="domcontentloaded")
    cell = page.locator(f'tr:has-text("{sku}") td[data-col="quantity"]').first
    cell.wait_for(timeout=8000)
    return cell


def _close(page):
    page.locator(f"{EDITING} [name=value]").last.press("Escape")
    settled(page, "body")


def test_quantity_cell_shows_it_is_editable_and_reacts_as_a_whole(page, ui_server, api):
    sku = f"CUE-{uuid.uuid4().hex[:6].upper()}"
    _item(api, sku)
    opened: list[str] = []
    page.on("request", lambda r: "/paired-edit" in r.url and opened.append(r.url))
    cell = _qty_cell(page, ui_server, sku)

    expect(cell).to_have_attribute("data-tip", HINT)
    expect(cell).to_have_css("cursor", "pointer")
    for half in (".paired-primary", ".paired-secondary"):
        expect(cell.locator(half)).to_have_css("border-bottom-style", "dashed")

    # The unused space: the cell's left padding, clear of the right-aligned figure and unit.
    cell.dblclick(position={"x": 3, "y": 8})
    qty_input = page.locator(f"{EDITING} input[name=value]:not([type=hidden])")
    expect(qty_input).to_be_visible(timeout=6000)
    expect(page.locator(f"{EDITING} .combobox-input")).to_have_count(0)
    assert len(opened) == 1 and "/field/quantity/paired-edit" in opened[0], opened
    _close(page)

    page.locator(f'tr:has-text("{sku}") td[data-col="quantity"] .paired-primary').dblclick()
    expect(qty_input).to_be_visible(timeout=6000)
    expect(page.locator(f"{EDITING} .combobox-input")).to_have_count(0)
    assert len(opened) == 2 and "/field/quantity/paired-edit" in opened[1], opened
    _close(page)

    page.locator(f'tr:has-text("{sku}") td[data-col="quantity"] .paired-secondary').dblclick()
    expect(page.locator(f"{EDITING} .combobox-input")).to_be_visible(timeout=6000)
    page.wait_for_timeout(600)  # a second request would have left by now
    assert len(opened) == 3 and "/field/sell_by/paired-edit" in opened[2], opened


def test_read_only_quantity_cell_shows_no_cue_and_opens_nothing(page, ui_server, api, api_server,
                                                               browser_context):
    tag = uuid.uuid4().hex[:6]
    sku = f"CUR-{tag.upper()}"
    r = api.patch("/companies/me/role-permissions",
                  json={"perm_key": "edit_inventory_amounts", "role_key": "operator",
                        "granted": False})
    assert r.status_code == 200, r.text
    r = api.post("/companies/me/users",
                 json={"email": f"cue-{tag}@celerp.test", "name": "Operator",
                       "role": "operator", "password": "pw12345a"})
    assert r.status_code == 200, r.text
    _item(api, sku)

    clear_session_registry()
    lr = httpx.post(f"{api_server}/auth/login",
                    json={"email": f"cue-{tag}@celerp.test", "password": "pw12345a"}, timeout=10)
    assert lr.status_code == 200, lr.text
    try:
        set_session_cookies(browser_context, lr.json()["access_token"])
        opened: list[str] = []
        page.on("request", lambda r: "/paired-edit" in r.url and opened.append(r.url))
        cell = _qty_cell(page, ui_server, sku)
        for half in ("primary", "secondary"):
            value = cell.locator(f".paired-{half}")
            expect(value).to_have_class(css_class(f"paired-{half}--readonly"))
            expect(value).to_have_css("border-bottom-style", "none")
            expect(value).to_have_css("cursor", "default")
        expect(cell).not_to_have_attribute("data-tip", HINT)
        expect(cell).to_have_css("cursor", "auto")

        cell.dblclick(position={"x": 3, "y": 8})
        cell.locator(".paired-primary").dblclick()
        cell.locator(".paired-secondary").dblclick()
        page.wait_for_timeout(600)  # a second request would have left by now
        expect(page.locator("td.cell--editing")).to_have_count(0)
        assert opened == []
    finally:
        api.patch("/companies/me/role-permissions",
                  json={"perm_key": "edit_inventory_amounts", "role_key": "operator",
                        "granted": True})
