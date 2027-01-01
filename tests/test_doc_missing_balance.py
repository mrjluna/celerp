# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: BUSL-1.1

"""Review item 20: an issued invoice whose record holds no balance gives one balance in its
header strip and its totals: the one worked out from its total, payments and credits, or Not set
in both places when that cannot be established. A recorded zero stays zero."""

from __future__ import annotations

from decimal import Decimal

import pytest
from bs4 import BeautifulSoup
from fasthtml.common import to_xml

from celerp.services.doc_balance import resolved_balance
from ui.i18n import t
from ui.routes.documents import _doc_detail

_LINES = [{"name": "Row", "quantity": 1, "unit_price": 100}]
_CASES = {
    "unpaid": ({"total": 100}, "$100.00"),
    "partially paid": ({"total": 100, "status": "partial", "amount_paid": 40,
                        "payments": [{"index": 0, "amount": 40, "status": "active"}]}, "$60.00"),
    "paid amount read from its payments": ({"total": 100, "status": "partial", "payments": [
        {"index": 0, "amount": 50, "refunded": 10, "status": "active"},
        {"index": 1, "amount": 25, "status": "voided"}]}, "$60.00"),
    "credited": ({"total": 100, "status": "partial", "credited": 30}, "$70.00"),
    "no total recorded": ({}, None),
    "recorded zero": ({"total": 100, "amount_outstanding": 0}, "$0.00"),
    "recorded under its older key": ({"total": 100, "outstanding_balance": 12.5}, "$12.50"),
}


def _balances(fields: dict) -> tuple[str, str]:
    doc = {"entity_id": "doc:b1", "id": "doc:b1", "doc_type": "invoice", "status": "final", "currency": "USD",
           "line_items": _LINES} | fields
    page = BeautifulSoup(to_xml(_doc_detail(doc)), "html.parser")
    return (page.select_one("#strip-doc-outstanding").get_text(strip=True),
            page.select_one(".total-row--balance .total-value").get_text(strip=True))


@pytest.mark.parametrize("case", _CASES)
def test_the_header_and_the_totals_give_one_balance(case):
    fields, expected = _CASES[case]
    shown = expected or t("doc.not_set")
    assert _balances(fields) == (shown, shown)


def test_a_missing_balance_is_worked_out_and_a_recorded_one_is_kept():
    assert resolved_balance({"doc_type": "invoice", "total": 100, "amount_paid": 40, "credited": 30}) == Decimal("30.00")
    # Goods sent back to the supplier come off what a bill owes.
    assert resolved_balance({"doc_type": "bill", "total": 100, "returned_credit": 25}) == Decimal("75.00")
    assert resolved_balance({"doc_type": "invoice", "total": 100, "amount_outstanding": 0}) == 0
    assert resolved_balance({"doc_type": "invoice"}) is None
    assert resolved_balance({"doc_type": "invoice", "total": "n/a"}) is None
    assert resolved_balance({"doc_type": "invoice", "total": 100, "amount_outstanding": "n/a"}) is None
