# Copyright (c) 2026 Noah Severs. All rights reserved.
# SPDX-License-Identifier: LicenseRef-Proprietary
"""Browser test (INV-010): the inventory filter bar (Category, Type, Location, Clear filters)
filters in the URL, alone or combined, survives a reload, and the cards count what it lists."""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.browser


@pytest.fixture()
def seeded(api):
    tag = uuid.uuid4().hex[:5].upper()
    a = api.post("/companies/me/locations", json={"name": f"Shelf A {tag}", "type": "warehouse"}).json()["id"]
    b = api.post("/companies/me/locations", json={"name": f"Shelf B {tag}", "type": "warehouse"}).json()["id"]
    rows = [("RING", "stocked", a), ("RING", "component", b), ("CHAIN", "stocked", b)]
    for i, (cat, kind, loc) in enumerate(rows):
        r = api.post("/items", json={"sku": f"F{tag}-{i}", "name": f"F{tag} {i}", "quantity": 1, "sell_by": "piece",
                                     "category": f"{cat}{tag}", "inventory_type": kind, "location_id": loc})
        assert r.status_code in (200, 201), r.text
    return tag, a, b


def _skus(page, tag):
    return sorted(set(re.findall(rf"F{tag}-\d", page.locator("#data-table").inner_text())))


def _pick(page, name, value):
    with page.expect_navigation():
        page.locator(f".inventory-filters select[name='{name}']").select_option(value)
    page.wait_for_selector("#data-table", timeout=10000)


def test_each_filter_alone_and_combined(page, ui_server, api, seeded):
    tag, a, b = seeded
    page.goto(f"{ui_server}/inventory?q=F{tag}", wait_until="domcontentloaded")
    page.wait_for_selector("#data-table", timeout=10000)
    assert _skus(page, tag) == [f"F{tag}-0", f"F{tag}-1", f"F{tag}-2"]

    _pick(page, "category", f"RING{tag}")
    assert _skus(page, tag) == [f"F{tag}-0", f"F{tag}-1"] and f"q=F{tag}" in page.url

    _pick(page, "inventory_type", "stocked")
    assert _skus(page, tag) == [f"F{tag}-0"]

    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("#data-table", timeout=10000)
    assert _skus(page, tag) == [f"F{tag}-0"]
    assert page.locator(".inventory-filters select[name='inventory_type']").input_value() == "stocked"

    with page.expect_navigation():
        page.locator(".inventory-filters a", has_text="Clear filters").click()
    page.wait_for_selector("#data-table", timeout=10000)
    assert _skus(page, tag) == [f"F{tag}-0", f"F{tag}-1", f"F{tag}-2"] and f"q=F{tag}" in page.url

    _pick(page, "location_id", b)
    assert _skus(page, tag) == [f"F{tag}-1", f"F{tag}-2"]
    # The cards count what the list shows.
    counts = [int(x) for x in page.locator(".status-card-count").all_inner_texts()]
    assert counts[0] == 2
