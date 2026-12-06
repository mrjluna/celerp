# Copyright (c) 2026 Noah Severs. All rights reserved.
# SPDX-License-Identifier: LicenseRef-Proprietary
"""GEN-045: opening an edit cell on Company Details (a dropdown, a date, plain text) does not move
the rows below it, and its Save and Cancel stay reachable."""
import pytest

pytestmark = pytest.mark.browser

_ROWS_JS = "[...document.querySelectorAll('main tr')].map(e => Math.round(e.getBoundingClientRect().y))"


def _same(a, b) -> bool:
    """Row tops match to the pixel the editor's border can add."""
    return len(a) == len(b) and all(abs(x - y) <= 1 for x, y in zip(a, b))


@pytest.mark.parametrize("label", ["Timezone", "Currency", "Fiscal year start", "Business type", "Phone"])
@pytest.mark.parametrize("width", [1280, 390])
def test_editing_a_company_field_does_not_push_the_rows_below(page, ui_server, label, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{ui_server}/finance/company-details", wait_until="domcontentloaded")
    row = page.locator(f"tr:has(> :first-child:text-is('{label}'))")
    row.wait_for()
    before = page.evaluate(_ROWS_JS)
    row.locator("td").last.dblclick()
    page.wait_for_selector("td.cell--editing")
    after = page.evaluate(_ROWS_JS)
    assert _same(after, before), [(a, b) for a, b in zip(before, after) if a != b][:5]
    save = page.locator("td.cell--editing .cell-edit-actions .btn--primary")
    cancel = page.locator("td.cell--editing .cell-edit-actions .btn--secondary")
    assert save.is_visible() and cancel.is_visible()
    box = save.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width
    cancel.click()
    page.wait_for_selector("td.cell--editing", state="detached")
    assert _same(page.evaluate(_ROWS_JS), before)
