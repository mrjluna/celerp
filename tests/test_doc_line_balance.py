# Copyright (c) 2026 Noah Severs. All rights reserved.
# SPDX-License-Identifier: LicenseRef-Proprietary
"""GEN-067: the Returns and Receipts tab figures, read from the document's own lines."""
from __future__ import annotations

import pytest
from fasthtml.common import to_xml

from memo_draw_support import auth, drawn, lot, ok, state
from ui.routes.documents import _line_balance_section


def _cells(html: str) -> list[str]:
    """The figure of each number cell, without the unit beside it."""
    import re
    return [c.split()[0] for c in re.findall(r'<td class="cell--number">([^<]*)</td>', html)]


def _memo(invoiced, returned, out) -> dict:
    return {"doc_type": "memo", "status": "final", "line_items": [
        {"sku": "A", "name": "Ring", "quantity": 10, "out_quantity": out, "invoiced_quantity": invoiced,
         "returned_quantity": returned, "sell_by": "piece"}]}


def test_memo_tells_invoiced_goods_from_returned_ones():
    """10 sent and 3 invoiced: nothing came back, and the section shows although nothing did.
    Then 2 come back."""
    html = to_xml(_line_balance_section(_memo(invoiced=3, returned=0, out=7)))
    assert _cells(html) == ["10", "3", "0", "7"] * 2
    assert "Sent 10, invoiced 3, 0 came back; 7 still out" in html

    html = to_xml(_line_balance_section(_memo(invoiced=3, returned=2, out=5)))
    assert _cells(html) == ["10", "3", "2", "5"] * 2
    assert "Sent 10, invoiced 3, 2 came back; 5 still out" in html


def test_memo_goods_no_longer_out_are_not_taken_as_returned():
    """A line with nothing out and no return recorded (not shipped yet) has nothing back."""
    doc = {"doc_type": "memo", "status": "final", "line_items": [
        {"sku": "A", "name": "Ring", "quantity": 5, "out_quantity": 5},
        {"sku": "B", "name": "Pin", "quantity": 1}]}
    assert "empty-section" in to_xml(_line_balance_section(doc))


@pytest.mark.asyncio
async def test_memo_response_counts_invoiced_and_returned_apart(client, session):
    """The memo the API answers with: 10 out, 3 drawn onto an invoice, then 2 set as available.
    A second line never shipped has nothing back."""
    h = await auth(session)
    ids = [await lot(client, h, sku, qty, price=10.0) for sku, qty in (("LB-1", 10), ("LB-2", 4))]
    memo = (await ok(await client.post("/docs", headers=h, json={"doc_type": "memo", "line_items": [
        {"item_id": i, "sku": s, "description": s, "quantity": q, "unit_price": 10.0, "sell_by": "piece"}
        for i, s, q in zip(ids, ("LB-1", "LB-2"), (10, 4))]})))["id"]
    await ok(await client.post(f"/docs/{memo}/finalize", headers=h))
    lids = [li["line_id"] for li in (await state(client, h, memo))["line_items"]]
    await ok(await client.post(f"/docs/{memo}/fulfill-lines", headers=h, json={"line_ids": lids[:1]}))

    async def figures() -> list[tuple]:
        doc = await state(client, h, memo)
        return [(li.get("invoiced_quantity"), li.get("returned_quantity"), li.get("out_quantity") or 0)
                for li in doc["line_items"]], to_xml(_line_balance_section(doc))

    assert (await figures())[0] == [(0, 0, 10), (0, 0, 0)]
    await drawn(client, h, memo, {lids[0]: 3})
    lines, html = await figures()
    assert lines == [(3, 0, 7), (0, 0, 0)]
    assert [c for c in _cells(html)[:4]] == ["10", "3", "0", "7"]

    await ok(await client.post(f"/docs/{memo}/set-available", headers=h,
                               json={"line_ids": lids[:1], "quantities": {lids[0]: 2}}))
    lines, html = await figures()
    assert lines == [(3, 2, 5), (0, 0, 0)]
    assert [c for c in _cells(html)[:4]] == ["10", "3", "2", "5"]

    await ok(await client.post(f"/docs/{memo}/set-available", headers=h, json={"line_ids": lids[:1]}))
    assert (await figures())[0] == [(3, 7, 0), (0, 0, 0)]


def test_part_quantities_add_up_without_float_noise():
    doc = {"doc_type": "purchase_order", "status": "sent", "line_items": [
        {"sku": "A", "name": "Wire", "quantity": 10, "quantity_received": 9.9, "sell_by": "g"},
        {"sku": "B", "name": "Chain", "quantity": 0.2, "quantity_received": 0.1, "unit": "g"}]}
    assert _cells(to_xml(_line_balance_section(doc))) == ["10", "9.9", "0", "0.1", "0.2", "0.1", "0", "0.1",
                                                          "10.2", "10", "0", "0.2"]


def test_consignment_in_holds_what_it_did_not_send_back():
    doc = {"doc_type": "consignment_in", "status": "received", "line_items": [
        {"sku": "A", "name": "Ring", "quantity": 4, "quantity_received": 4, "quantity_sent_back": 1, "sell_by": "piece"}]}
    html = to_xml(_line_balance_section(doc))
    assert _cells(html)[:3] == ["4", "1", "3"]
    assert "Received 4, sent back 1; 3 still held" in html


def test_nothing_moved_reads_as_an_empty_section_and_other_types_have_none():
    draft_memo = {"doc_type": "memo", "status": "draft", "line_items": [{"sku": "A", "quantity": 2}]}
    assert "empty-section" in to_xml(_line_balance_section(draft_memo))
    assert _line_balance_section({"doc_type": "invoice", "line_items": [{"sku": "A", "quantity": 1}]}) == ""


def test_returned_goods_read_in_the_lines_own_unit():
    """Two boxes of 12 came in and 12 pieces went back: one box went back, one is still held."""
    doc = {"doc_type": "consignment_in", "status": "partial_returned", "line_items": [
        {"sku": "A", "name": "Ring", "unit": "box", "quantity": 2, "quantity_received": 2,
         "quantity_sent_back": 12, "quantity_brought_in": 24}]}
    html = to_xml(_line_balance_section(doc))
    assert [c for c in _cells(html)[:3]] == ["2", "1", "1"]
    assert "Received 2, sent back 1; 1 still held" in html


def test_returned_goods_nobody_can_trace_show_no_figure():
    doc = {"doc_type": "consignment_in", "status": "partial_returned", "returned_items": [{"quantity_returned": 1}],
           "line_items": [{"sku": "A", "name": "Ring", "quantity": 4, "quantity_received": 4, "sell_by": "piece"}]}
    html = to_xml(_line_balance_section(doc))
    assert html.count("cell-empty") == 4 and "doc-line-balance\">" not in html.replace('id="doc-line-balance">', "")


def test_a_freight_line_never_blanks_the_goods_returned():
    doc = {"doc_type": "purchase_order", "status": "partial_returned", "returned_items": [{"quantity_returned": 3}],
           "line_items": [{"sku": "R", "name": "Ring", "quantity": 10, "quantity_received": 10,
                           "quantity_sent_back": 3, "quantity_brought_in": 10, "sell_by": "piece"},
                          {"name": "Freight", "receive_as": "expense", "quantity": 1, "quantity_received": 1}]}
    html = to_xml(_line_balance_section(doc))
    assert "cell-empty" not in html and 'class="doc-line-balance"' in html
    assert "Received 10 of 10 ordered" in html  # the goods alone: freight is not counted among them


_BOX_AND_KG = [{"sku": "A", "name": "Tea", "unit": "box"}, {"sku": "B", "name": "Rice", "unit": "kg"}]


@pytest.mark.parametrize("lines", [_BOX_AND_KG, [_BOX_AND_KG[0], {"sku": "B", "name": "Rice"}], [{"sku": "A", "name": "Tea"}]],
                         ids=["mixed units", "one unit missing", "no unit"])
@pytest.mark.parametrize("doc_type, figures", [
    ("purchase_order", {"quantity": 2, "quantity_received": 2}),
    ("consignment_in", {"quantity": 2, "quantity_received": 2, "quantity_sent_back": 1, "quantity_brought_in": 2}),
    ("memo", {"quantity": 2, "invoiced_quantity": 1, "returned_quantity": 0, "out_quantity": 1})])
def test_goods_without_one_shared_unit_have_no_total(doc_type, figures, lines):
    """Two boxes and two kilograms are not four of anything: the lines show, no total does."""
    html = to_xml(_line_balance_section({"doc_type": doc_type, "status": "final",
                                         "line_items": [{**li, **figures} for li in lines]}))
    assert html.count("<tr>") == len(lines) + 1 and "<tfoot" not in html
    assert 'class="doc-line-balance"' not in html
