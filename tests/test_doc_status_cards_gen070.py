# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""GEN-070: each document list's status cards, on statuses that exist, valued over every
matching document in the company currency."""
from __future__ import annotations

import re

from urllib.parse import urlencode

import pytest
from fasthtml.common import to_xml

from celerp_docs.routes import _doc_summary
from test_contact_money_cards import _day, _ok
from test_helpers import mark_running
from ui.routes.documents import _doc_status_cards

# Invoices, bills, memos, credit notes and consignments in open on All issued, and keep All one
# click away; supplier credits open on All and still offer All issued (merge decision F).
_EXPECTED = {
    "invoice": ["Pro forma", "All issued", "Awaiting payment", "Overdue", "Unfulfilled", "Paid", "Void"],
    "memo": ["All", "Draft", "All issued", "Out", "Partially returned", "Overdue", "Converted", "Closed", "Void"],
    "credit_note": ["All", "Draft", "All issued", "Not restocked", "Unapplied", "Applied", "Refunded", "Void"],
    "debit_note": ["All", "Draft", "All issued", "Unapplied", "Applied", "Refunded", "Void"],
    "purchase_order": ["All", "Draft", "Sent", "Partially received", "Received", "Partially returned", "Returned",
                       "Void"],
    "bill": ["All", "Draft", "All issued", "Not stocked goods", "Awaiting payment", "Overdue", "Paid", "Void"],
    "consignment_in": ["All", "Draft", "All issued", "In", "Partially returned", "Overdue", "Converted", "Closed",
                       "Void"],
}
# The one-click views each list keeps, by the filter the card's link applies: the old addresses.
_VIEWS = {
    "bill": {"not stocked goods": "not_stocked=1"},
    "credit_note": {"not restocked": "not_restocked=1"},
    "memo": {"overdue": "overdue_only=1", "converted": "status=converted"},
    "consignment_in": {"overdue": "overdue_only=1", "converted": "status=converted"},
}
_OPENS_ON = {"invoice": "All issued", "memo": "All issued", "credit_note": "All issued", "bill": "All issued",
             "consignment_in": "All issued", "debit_note": "All", "purchase_order": "All"}
TODAY = "2026-12-30"


def _labels(html: str) -> list[str]:
    return re.findall(r'class="status-card-label">([^<]*)<', html)


def _cards(html: str) -> dict[str, dict]:
    """Each card by its lowercased label: its count, its total (None when it shows none), its
    link and whether it is the active one."""
    out = {}
    for tag, body in re.findall(r'(<a [^>]*class="status-card[^"]*"[^>]*>)(.*?)</a>', html, re.S):
        total = re.search(r'status-card-total">([^<]*)<', body)
        out[re.search(r'status-card-label">([^<]*)<', body).group(1).lower()] = {
            "count": int(re.search(r'status-card-count">(\d+)<', body).group(1)),
            "total": total.group(1) if total and total.group(1).strip("\xa0 ") else None,
            "href": re.search(r'href="([^"]*)"', tag).group(1).replace("&amp;", "&"),
            "active": 'aria-current="true"' in tag,
        }
    return out


@pytest.mark.parametrize("doc_type", list(_EXPECTED))
def test_the_card_set_of_each_list(doc_type):
    html = to_xml(_doc_status_cards({}, doc_type, {}, currency="USD"))
    assert [x.lower() for x in _labels(html)] == [x.lower() for x in _EXPECTED[doc_type]]


@pytest.mark.parametrize("doc_type", list(_EXPECTED))
def test_the_list_opens_on_one_card_and_all_opens_its_own_set(doc_type):
    """With no status filter exactly one card is active, the one whose set the list shows; an
    All card beside All issued names its own set in its link and is the active one there."""
    cards = _cards(to_xml(_doc_status_cards({}, doc_type, {"type": doc_type}, currency="USD")))
    assert [label for label, c in cards.items() if c["active"]] == [_OPENS_ON[doc_type].lower()]
    if "all" in cards:
        assert "view=all" in cards["all"]["href"].split("?", 1)[1].split("&")
        chosen = _cards(to_xml(_doc_status_cards({}, doc_type, {"type": doc_type, "view": "all"}, currency="USD")))
        assert [label for label, c in chosen.items() if c["active"]] == ["all"]


@pytest.mark.parametrize("doc_type", list(_VIEWS))
def test_each_list_links_to_its_one_click_views(doc_type):
    """Not stocked, Not restocked, Overdue and Converted are one click from their lists, each
    by the address it always had, counting the documents that address lists."""
    summary = {"not_stocked_count": 2, "not_restocked_count": 3, "overdue_count": 4, "count_by_status": {"converted": 5}}
    counts = {"not stocked goods": 2, "not restocked": 3, "overdue": 4, "converted": 5}
    cards = _cards(to_xml(_doc_status_cards(summary, doc_type, {"type": doc_type}, currency="USD")))
    for label, param in _VIEWS[doc_type].items():
        assert param in cards[label]["href"].split("?", 1)[1].split("&"), (doc_type, label)
        assert cards[label]["count"] == counts[label], (doc_type, label)
        chosen = _cards(to_xml(_doc_status_cards(summary, doc_type, {"type": doc_type, **dict([param.split("=")])},
                                                 currency="USD")))
        assert [name for name, c in chosen.items() if c["active"]] == [label], (doc_type, label)


def _note(doc_type: str, status: str, total: float, outstanding: float, **more) -> dict:
    return {"doc_type": doc_type, "status": status, "total": total, "amount_outstanding": outstanding,
            "amount_paid": total - outstanding, "currency": "USD", **more}


def _applied(amount: float) -> list[dict]:
    return [{"method": "applied", "amount": amount, "status": "active"}]


def _refunded(amount: float) -> list[dict]:
    return [{"method": "refund", "amount": amount, "status": "active", "bank_account": "1111"}]


@pytest.mark.parametrize("doc_type", ["credit_note", "debit_note"])
def test_cards_are_valued_by_status_and_unapplied_by_what_is_left(doc_type):
    """A credit memo's cards read how its credit stands, not the status it is stored in: of two
    memos stored as paid, the one applied to a document is Applied and the one wholly refunded is
    Refunded; one emailed after it was applied is still Applied; one partly applied is Unapplied
    at what is left of it."""
    notes = [
        _note(doc_type, "draft", 5.0, 5.0),
        _note(doc_type, "final", 40.0, 40.0),
        _note(doc_type, "partial", 30.0, 10.0, payments=_applied(20.0)),
        _note(doc_type, "paid", 60.0, 0.0, payments=_applied(60.0)),
        _note(doc_type, "paid", 35.0, 0.0, payments=_refunded(35.0)),
        _note(doc_type, "sent", 20.0, 0.0, finalized=True, payments=_applied(20.0)),
        _note(doc_type, "void", 7.0, 7.0),
    ]
    summary = _doc_summary(notes, TODAY, "USD", "invoice")
    # The stored statuses cannot tell the two settled memos apart; the resolved figures do.
    assert summary["count_by_status"]["paid"] == 2 and summary["total_by_status"]["paid"] == "95.00"
    assert summary["count_by_credit_status"] == {"unapplied": 2, "applied": 2, "refunded": 1}
    assert summary["total_by_credit_status"] == {"unapplied": "70.00", "applied": "80.00", "refunded": "35.00"}
    by = _cards(to_xml(_doc_status_cards(summary, doc_type, {}, currency="USD")))
    assert (by["all"]["count"], by["all"]["total"]) == (6, "$192.00")  # every listed document but the drafts
    assert (by["draft"]["count"], by["draft"]["total"]) == (1, "$5.00")
    assert (by["all issued"]["count"], by["all issued"]["total"]) == (5, "$185.00")
    assert (by["unapplied"]["count"], by["unapplied"]["total"]) == (2, "$50.00")  # what is left to apply, not the face total
    assert (by["applied"]["count"], by["applied"]["total"]) == (2, "$80.00")
    assert (by["refunded"]["count"], by["refunded"]["total"]) == (1, "$35.00")
    assert (by["void"]["count"], by["void"]["total"]) == (1, "$7.00")
    for label, standing in (("unapplied", "unapplied"), ("applied", "applied"), ("refunded", "refunded")):
        assert f"credit_status={standing}" in by[label]["href"].split("?", 1)[1].split("&"), label


def test_bill_cards_show_bill_money_and_no_invoice_money():
    """A list of bills totals its own bills: what was billed, what is still to pay and what was
    paid. An invoice's money is on none of its cards, and none of it is a receivable."""
    docs = [
        {"doc_type": "bill", "status": "awaiting_payment", "total": 120.0, "amount_outstanding": 120.0, "currency": "USD"},
        {"doc_type": "bill", "status": "paid", "total": 80.0, "amount_outstanding": 0, "amount_paid": 80.0, "currency": "USD"},
        {"doc_type": "invoice", "status": "sent", "total": 999.0, "amount_outstanding": 999.0, "currency": "USD"},
    ]
    summary = _doc_summary(docs, TODAY, "USD", "bill")
    assert (summary["ar_total"], summary["ar_paid"], summary["ar_outstanding"]) == ("0.00", "0.00", "0.00")
    html = to_xml(_doc_status_cards(summary, "bill", {}, currency="USD"))
    by = _cards(html)
    assert by["all issued"]["total"] == "$200.00"
    assert by["awaiting payment"]["total"] == "$120.00"
    assert by["paid"]["total"] == "$80.00"
    assert "999" not in html
    # The same documents on the invoice list: the invoice's money, none of the bills'.
    invoices = to_xml(_doc_status_cards(_doc_summary(docs, TODAY, "USD", "invoice"), "invoice", {}, currency="USD"))
    assert _cards(invoices)["awaiting payment"]["total"] == "$999.00"
    assert "120.00" not in invoices and "80.00" not in invoices and "200.00" not in invoices


@pytest.mark.parametrize("doc_type", ["credit_note", "debit_note"])
def test_all_issued_is_valued_under_the_status_rule(doc_type):
    """GEN-082: under the status totals rule every card that counts shows a total, All issued too:
    the documents it opens (neither draft nor void), in the company currency."""
    summary = {"total_count": 3, "all_issued_count": 2,
               "count_by_status": {"draft": 1, "final": 1, "paid": 1, "void": 1},
               "total_by_status": {"draft": 5.0, "final": 40.0, "paid": 60.0, "void": 7.0}}
    by = _cards(to_xml(_doc_status_cards(summary, doc_type, {}, currency="USD")))
    assert by["all issued"]["total"] == "$100.00"
    assert by["all"]["total"] == "$107.00" and by["draft"]["total"] == "$5.00"


def _line(amount: float) -> list[dict]:
    return [{"name": "Service", "quantity": 1, "unit_price": amount, "line_total": amount}]


async def _issued(api, doc_type: str, contact: dict, amount: float, **extra) -> str:
    doc = await _ok(await api.post("/docs", json={
        "doc_type": doc_type, "contact_id": contact["id"], "contact_name": contact["name"],
        "issue_date": _day(1), "line_items": _line(amount), "total": amount, **extra}))
    await _ok(await api.post(f"/docs/{doc['id']}/finalize", json={}))
    return doc["id"]


async def _refund(api, note: str, amount: float) -> None:
    await _ok(await api.post(f"/docs/{note}/cn-refund", json={"amount": amount, "date": _day(), "bank_account": "1111"}))


async def _customer_credits(api) -> dict[str, tuple[str, float]]:
    """Credit notes in every standing, by name: (id, total). Each credits an invoice already
    paid, so issuing it settles nothing and its credit stays to apply or refund."""
    customer = {"name": "Credit Customer", **await _ok(await api.post(
        "/crm/contacts", json={"name": "Credit Customer", "contact_type": "customer"}))}

    async def note(amount: float, issue: bool = True) -> str:
        inv = await _issued(api, "invoice", customer, 100.0)
        await _ok(await api.post(f"/docs/{inv}/payment", json={
            "amount": 100.0, "method": "cash", "payment_date": _day(), "bank_account": "1111"}))
        if issue:
            return await _issued(api, "credit_note", customer, amount, original_doc_id=inv)
        return (await _ok(await api.post("/docs", json={
            "doc_type": "credit_note", "original_doc_id": inv, "contact_id": customer["id"],
            "contact_name": customer["name"], "line_items": _line(amount), "total": amount})))["id"]

    async def apply(credit: str, amount: float) -> None:
        owing = await _issued(api, "invoice", customer, amount)
        await _ok(await api.post(f"/docs/{credit}/apply-to-invoice", json={"target_doc_id": owing, "amount": amount}))

    made = {"draft": (await note(5.0, issue=False), 5.0), "open": (await note(40.0), 40.0),
            "partly": (await note(30.0), 30.0), "applied": (await note(60.0), 60.0),
            "refunded": (await note(35.0), 35.0), "emailed": (await note(20.0), 20.0),
            "emailed_open": (await note(15.0), 15.0), "void": (await note(7.0), 7.0)}
    await apply(made["partly"][0], 20.0)
    await apply(made["applied"][0], 60.0)
    await _refund(api, made["refunded"][0], 35.0)
    await apply(made["emailed"][0], 20.0)
    for name in ("emailed", "emailed_open"):
        await _ok(await api.post(f"/docs/{made[name][0]}/send", json={}))
    await _ok(await api.post(f"/docs/{made['void'][0]}/void", json={}))
    return made


async def _supplier_credits(api) -> dict[str, tuple[str, float]]:
    """Supplier credits in every standing, by name: (id, total)."""
    vendor = {"name": "Credit Vendor", **await _ok(await api.post(
        "/crm/contacts", json={"name": "Credit Vendor", "contact_type": "vendor"}))}

    async def note(amount: float, issue: bool = True) -> str:
        if issue:
            return await _issued(api, "debit_note", vendor, amount)
        return (await _ok(await api.post("/docs", json={
            "doc_type": "debit_note", "contact_id": vendor["id"], "contact_name": vendor["name"],
            "line_items": _line(amount), "total": amount})))["id"]

    async def apply(credit: str, amount: float) -> None:
        bill = await _issued(api, "bill", vendor, amount)
        await _ok(await api.post(f"/docs/{credit}/apply-to-bill", json={
            "target_doc_id": bill, "amount": amount, "date": _day()}))

    made = {"draft": (await note(5.0, issue=False), 5.0), "open": (await note(40.0), 40.0),
            "partly": (await note(30.0), 30.0), "applied": (await note(60.0), 60.0),
            "refunded": (await note(35.0), 35.0), "void": (await note(7.0), 7.0)}
    await apply(made["partly"][0], 20.0)
    await apply(made["applied"][0], 60.0)
    await _refund(api, made["refunded"][0], 35.0)
    await _ok(await api.post(f"/docs/{made['void'][0]}/void", json={}))
    return made


@pytest.mark.asyncio
@pytest.mark.parametrize("doc_type", ["credit_note", "debit_note"])
async def test_a_credit_card_opens_the_notes_it_counts_and_values(owner_ui, monkeypatch, doc_type):
    """Merge point 6, on the real list: the refunded note and the applied note are both stored
    as paid, and each is counted, valued and listed by its own card only. A partly applied note
    and one emailed while open stay Unapplied; one emailed after it was applied stays Applied."""
    mark_running(monkeypatch, "celerp-docs")
    api = owner_ui.api
    made = await (_customer_credits if doc_type == "credit_note" else _supplier_credits)(api)
    stored = {name: (await _ok(await api.get(f"/docs/{doc_id}")))["status"] for name, (doc_id, _t) in made.items()}
    assert (stored["applied"], stored["refunded"]) == ("paid", "paid"), stored

    emailed = {"emailed", "emailed_open"} & set(made)
    expected = {
        "all": set(made) - {"draft"},
        "draft": {"draft"},
        "all issued": set(made) - {"draft", "void"},
        "unapplied": {"open", "partly"} | ({"emailed_open"} & emailed),
        "applied": {"applied"} | ({"emailed"} & emailed),
        "refunded": {"refunded"},
        "void": {"void"},
    }
    if doc_type == "credit_note":
        # None of these notes took goods back into stock; the card counts them and shows no value.
        expected["not restocked"] = expected["all issued"]
    left = {"open": 40.0, "partly": 10.0, "emailed_open": 15.0}
    r = await owner_ui.get("/docs?" + urlencode({"type": doc_type, "preset": "all"}))
    assert r.status_code == 200, r.text
    cards = _cards(r.text)
    assert set(cards) == set(expected)
    name_of = {doc_id: name for name, (doc_id, _t) in made.items()}
    for label, names in expected.items():
        card = cards[label]
        landing = await owner_ui.get(card["href"] + "&per_page=500", follow_redirects=True)
        assert landing.status_code == 200, (label, card["href"])
        rows = {name_of.get(i, i) for i in set(re.findall(r'href="/docs/(doc:[^"/?#]+)"', landing.text))}
        assert rows == names, (label, card["href"])
        assert card["count"] == len(names), label
        value = sum(left[n] for n in names) if label == "unapplied" else sum(made[n][1] for n in names)
        if label == "not restocked":
            assert card["total"] is None
        else:
            assert re.sub(r"[^0-9.,]", "", card["total"]) == f"{value:,.2f}", label
        # The card the page landed on is the one it marks, and it still counts its rows.
        assert [k for k, c in _cards(landing.text).items() if c["active"]] == [label], label
