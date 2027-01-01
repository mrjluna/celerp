# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""GEN-100: a credit memo's and a vendor credit memo's summary strip gives its reference (the
vendor's own on a vendor credit memo), then its reason and its amounts last; a memo with no
reason reads Not set. The reference is the page's own cell: click to edit where the page allows
it, read-only on a void memo."""
from __future__ import annotations

import pytest
from bs4 import BeautifulSoup
from fasthtml.common import Span, to_xml

from ui.i18n import t
from ui.routes.documents import _doc_summary_strip


def _facts(doc: dict) -> list[tuple[str, str]]:
    html = to_xml(_doc_summary_strip(doc, "USD", lambda field, value: Span(value or ""), 5))
    return [(f.select_one(".meta-label").get_text(strip=True), f.select_one(".meta-value").get_text(strip=True))
            for f in BeautifulSoup(html, "html.parser").select(".doc-summary-fact")]


@pytest.mark.parametrize("doc_type", ["credit_note", "debit_note"])
def test_a_credit_memo_strip_gives_its_reason_before_its_amounts(doc_type):
    facts = _facts({"doc_type": doc_type, "issue_date": "2026-12-01", "total": 10, "line_items": [],
                    "reference": "RMA-17"})
    assert len(facts) == 6, facts
    reference = t("doc.reference") if doc_type == "credit_note" else t("label.reference")
    assert facts[2] == (reference.rstrip(":"), "RMA-17"), facts
    assert facts[3] == (t("label.reason"), t("doc.not_set")), facts
    assert facts[-1][0] == t("doc.unapplied") and facts[-2][0] == t("th.total")


@pytest.mark.parametrize("field", ["due_date", "payment_due_date"])
@pytest.mark.parametrize("doc_type", ["credit_note", "debit_note"])
def test_a_due_date_given_to_a_credit_memo_is_shown(doc_type, field):
    """Review item 8: a note rarely has a due date; one that was given shows, the rest unchanged."""
    facts = _facts({"doc_type": doc_type, "issue_date": "2026-12-01", field: "2026-12-31", "total": 10, "line_items": []})
    assert len(facts) == 7 and facts[2] == (t("doc.due_date").rstrip(":"), "2026-12-31"), facts
    assert facts[4][0] == t("label.reason") and facts[-1][0] == t("doc.unapplied")


@pytest.mark.parametrize("given", [{"commission_contact_id": "contact:agent", "commission_contact_name": "Agent Ann"},
                                   {"commission_rate_pct": 5}, {}])
@pytest.mark.parametrize("doc_type", ["bill", "purchase_order", "consignment_in"])
def test_a_vendor_document_shows_the_commission_it_carries(doc_type, given):
    """Review item 8: existing commission details show; without any the section stays away."""
    from ui.routes.documents import _doc_detail

    html = to_xml(_doc_detail({"entity_id": "doc:v1", "id": "doc:v1", "doc_type": doc_type, "status": "draft",
                               "currency": "USD", "total": 10, "line_items": [], **given}))
    assert (t("page.sales_commissions") in html) is bool(given)


def test_a_stated_reason_is_shown():
    facts = _facts({"doc_type": "credit_note", "issue_date": "2026-12-01", "total": 10, "line_items": [],
                    "reason": "Damaged in transit"})
    assert facts[3] == (t("label.reason"), "Damaged in transit")
    assert facts[2][1] == t("doc.not_set")


@pytest.mark.parametrize("doc_type", ["credit_note", "debit_note"])
@pytest.mark.parametrize("status, editable", [("draft", True), ("final", True), ("void", False)])
def test_a_credit_memo_page_shows_its_reference_and_edits_it_unless_void(doc_type, status, editable):
    """Review item 5: the reference was printed but missing from the page."""
    from ui.routes.documents import _doc_detail

    doc = {"entity_id": "doc:n1", "id": "doc:n1", "doc_type": doc_type, "status": status, "currency": "USD",
           "reference": "RMA-17", "total": 10, "line_items": [{"name": "Row", "quantity": 1, "unit_price": 10}]}
    strip = BeautifulSoup(to_xml(_doc_detail(doc)), "html.parser").select_one(".doc-summary-strip")
    assert "RMA-17" in strip.get_text(" ")
    assert ("/docs/doc:n1/field/reference/edit" in str(strip)) is editable
