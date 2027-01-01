"""The money on the Payments page: each payment and what was given back of it counted the
way its cash went, in the books' currency at the rate its bank entry used, by one
calculation for the cards and the footer."""
from __future__ import annotations

import re

import pytest

from tax_money_support import company, doc, finalized, get, line, ok, pay, post
from test_void_document_page import _browse, _chips, _payments_page
from ui.routes.documents import _payment_direction

_BANK = "1110"


def _books(settlement: float, issued: float | None = None) -> dict:
    return {"bank_account": _BANK, "base_currency": "USD", "doc_rate": issued or settlement,
            "settlement_rate": settlement}


def _doc(number: str, doc_type: str, payments: list[dict], currency: str = "USD", **fields) -> dict:
    return {"entity_id": f"doc:{number}", "doc_number": number, "doc_type": doc_type, "currency": currency, **fields,
            "payments": [{"index": n, "method": "cash", "payment_date": "2026-01-02", "status": "active", **p}
                         for n, p in enumerate(payments)]}


def _cards(html: str) -> dict[str, str]:
    """The figure on each status card that shows one, by the tab it opens."""
    cards = re.findall(r'<a href="/payments\?tab=(\w+)[^>]*class="status-card[^>]*>(.*?)</a>', html, re.S)
    return {tab: total.group(1) for tab, card in cards
            if (total := re.search(r'status-card-total">\$?([\d.,]+)<', card))}


def _listed(html: str) -> list[tuple[str, str]]:
    """The document and the amount of each row shown, in order."""
    rows = re.findall(r'<tr class="data-row.*?</tr>', html, re.S)
    return [(re.search(r'class="table-link">([^<]*)<', row).group(1),
             re.search(r'data-col="amount"[^>]*>([^<]*)<', row).group(1)) for row in rows]


async def _money(docs: list[dict], query: str = "") -> tuple[dict[str, str], list[str]]:
    """The card figures, and the footer's Received, Sent and Net (its size: red when negative)."""
    html = await _payments_page(docs, query)
    return _cards(html), _chips(html)


@pytest.mark.parametrize("doc_type,method,direction", [
    ("invoice", "cash", "received"), ("memo", "cash", "received"), ("bill", "transfer", "sent"),
    ("credit_note", "refund", "sent"), ("debit_note", "refund", "received"),
    ("invoice", "credit_note", None), ("credit_note", "applied", None), ("bill", "supplier_credit", None),
    ("invoice", "starting_balance", None), ("invoice", "withholding", None), ("bill", "debit_note", None)])
def test_a_payment_goes_the_way_its_cash_went(doc_type, method, direction):
    assert _payment_direction(doc_type, method) == direction


@pytest.mark.asyncio
async def test_each_part_payment_is_counted_at_the_rate_it_was_banked_at():
    """EUR 101 issued at 1.11 and paid in two halves at 1.20 came to 121.20 at the bank."""
    half = {"amount": 50.5, "books": _books(1.20, issued=1.11), "conversion_rate": 1.20}
    html = await _payments_page([_doc("INV-EUR", "invoice", [half, half], "EUR", conversion_rate=1.11)])
    assert _cards(html) == {"received": "121.20", "sent": "0.00"}
    assert _chips(html) == ["121.20", "0.00", "121.20"]
    assert [amount for _, amount in _listed(html)] == ["€50.50", "€50.50"]
    assert "doc-summary-alert" not in html


@pytest.mark.asyncio
async def test_a_part_refund_is_money_the_other_way_for_what_was_given_back():
    docs = [_doc("INV-1", "invoice", [{"amount": 100, "refunded": 30, "refund_date": "2026-01-05"}])]
    html = await _payments_page(docs)
    assert _cards(html) == {"received": "100.00", "sent": "30.00"}
    assert _chips(html) == ["100.00", "30.00", "70.00"]
    assert _listed(html) == [("INV-1", "$30.00"), ("INV-1", "$100.00")]
    sent = await _payments_page(docs, "&tab=sent")
    assert _cards(sent) == {"received": "100.00", "sent": "30.00"}
    assert _chips(sent) == ["0.00", "30.00", "30.00"] and "val-chip--alert" in sent
    assert _listed(sent) == [("INV-1", "$30.00")]


@pytest.mark.asyncio
async def test_a_part_refund_recorded_on_a_payment_counts_both_ways(client, session, monkeypatch):
    """Over the real API: 100 received, 30 of it given back."""
    auth = await company(session)
    inv = (await finalized(client, auth, await doc(client, auth, "invoice", [line(100.0)])))["id"]
    ok(await pay(client, auth, inv, 100.0, date="2026-01-10"))
    [payment] = (await get(client, auth, inv))["payments"]
    ok(await post(client, auth, f"/docs/{inv}/refund", {
        "payment_index": payment["index"], "amount": 30.0, "payment_date": "2026-02-10"}))
    html = await _browse(client, auth, monkeypatch)
    assert _cards(html) == {"received": "100.00", "sent": "30.00"}
    assert _chips(html) == ["100.00", "30.00", "70.00"]
    assert [amount for _, amount in _listed(html)] == ["$30.00", "$100.00"]


@pytest.mark.asyncio
async def test_payments_in_other_currencies_are_converted_not_added_as_they_stand():
    """100 USD and 100 THB are not 200: each is converted by its books, else its own rate,
    else its document's."""
    docs = [_doc("INV-USD", "invoice", [{"amount": 100}]),
            _doc("INV-THB", "invoice", [{"amount": 100, "books": _books(0.03, issued=0.028)}], "THB",
                 conversion_rate=0.028),
            _doc("BILL-EUR", "bill", [{"amount": 10, "conversion_rate": 1.25}], "EUR", conversion_rate=1.11),
            _doc("BILL-JPY", "bill", [{"amount": 1000}], "JPY", conversion_rate=0.0065)]
    html = await _payments_page(docs)
    assert _cards(html) == {"received": "103.00", "sent": "19.00"}
    assert _chips(html) == ["103.00", "19.00", "84.00"]
    assert dict(_listed(html)) == {"INV-USD": "$100.00", "INV-THB": "฿100.00", "BILL-EUR": "€10.00",
                                   "BILL-JPY": "¥1,000"}


@pytest.mark.asyncio
@pytest.mark.parametrize("unconverted", [
    _doc("INV-THB", "invoice", [{"amount": 100, "refunded": 40, "refund_date": "2026-01-03"}], "THB"),
    _doc("INV-THB", "invoice", [{"amount": 100}], "THB", conversion_rate="thirty"),
    _doc("INV-THB", "invoice", [{"amount": 100, "conversion_rate": 0}], "THB", conversion_rate=0.03),
    _doc("INV-THB", "invoice", [{"amount": 100}], "USD", conversion_rate=35),
    _doc("INV-THB", "invoice", [{"amount": 100, "books": {**_books(0.03), "base_currency": "EUR"}}], "THB"),
], ids=["missing", "malformed", "zero", "not-one-for-books", "other-books"])
async def test_a_payment_without_a_usable_rate_is_named_and_not_added(unconverted):
    docs = [_doc("INV-USD", "invoice", [{"amount": 100}]), unconverted]
    html = await _payments_page(docs)
    assert _cards(html) == {"received": "100.00", "sent": "0.00"}
    assert _chips(html) == ["100.00", "0.00", "100.00"]
    [note] = re.findall(r'class="doc-summary-item doc-summary-alert">([^<]*)<', html)
    assert "INV-THB" in note and "INV-USD" not in note
    assert ("INV-THB", "100.00") in [(number, re.sub(r"[^\d.]", "", amount)) for number, amount in _listed(html)]


@pytest.mark.asyncio
async def test_a_refund_counts_against_either_direction():
    docs = [_doc("INV-1", "invoice", [{"amount": 100, "refunded": 30, "refund_date": "2026-01-05"}]),
            _doc("BILL-1", "bill", [{"amount": 80, "refunded": 20, "refund_date": "2026-01-06"}])]
    assert await _money(docs) == ({"received": "120.00", "sent": "110.00"}, ["120.00", "110.00", "10.00"])
    received = await _payments_page(docs, "&tab=received")
    assert _listed(received) == [("BILL-1", "$20.00"), ("INV-1", "$100.00")]
    assert _chips(received) == ["120.00", "0.00", "120.00"]


@pytest.mark.asyncio
async def test_a_refund_keeps_the_rate_of_its_payment():
    docs = [_doc("BILL-EUR", "bill", [{"amount": 50.5, "books": _books(1.20, issued=1.11), "refunded": 10.1,
                                       "refund_date": "2026-01-05"}], "EUR", conversion_rate=1.11)]
    assert await _money(docs) == ({"received": "12.12", "sent": "60.60"}, ["12.12", "60.60", "48.48"])


@pytest.mark.asyncio
async def test_an_applied_credit_moves_no_money_even_when_given_back():
    given_back = {"amount": 40, "refunded": 40, "refund_date": "2026-01-05"}
    docs = [_doc("INV-1", "invoice", [{**given_back, "method": "credit_note"}, {"amount": 60}]),
            _doc("CN-1", "credit_note", [{**given_back, "method": "applied"}]),
            _doc("BILL-1", "bill", [{**given_back, "method": "supplier_credit"}])]
    html = await _payments_page(docs)
    assert _cards(html) == {"received": "60.00", "sent": "0.00"}
    assert _chips(html) == ["60.00", "0.00", "60.00"]
    assert len(_listed(html)) == 4
    assert _listed(await _payments_page(docs, "&tab=received")) == [("INV-1", "$60.00")]


@pytest.mark.asyncio
async def test_tax_the_payer_withheld_never_reached_the_bank():
    """980 of a payment of 1,000 came in; 300 of it went back."""
    docs = [_doc("INV-1", "invoice", [{"amount": 1000, "withheld": [{"amount": 20}], "refunded": 300,
                                       "refund_date": "2026-01-05"}])]
    assert await _money(docs) == ({"received": "980.00", "sent": "300.00"}, ["980.00", "300.00", "680.00"])


@pytest.mark.asyncio
async def test_a_refund_in_a_later_period_is_counted_in_that_period():
    docs = [_doc("INV-1", "invoice", [{"amount": 100, "payment_date": "2026-01-10", "refunded": 30,
                                       "refund_date": "2026-02-10"}])]
    assert await _money(docs, "&preset=custom&from=2026-01-01&to=2026-01-31") == (
        {"received": "100.00", "sent": "0.00"}, ["100.00", "0.00", "100.00"])
    assert await _money(docs, "&preset=custom&from=2026-02-01&to=2026-02-28") == (
        {"received": "0.00", "sent": "30.00"}, ["0.00", "30.00", "30.00"])


@pytest.mark.asyncio
async def test_cash_received_on_a_memo_is_received_and_its_part_refund_sent():
    docs = [_doc("MEMO-1", "memo", [{"amount": 100, "refunded": 40, "refund_date": "2026-01-05"}])]
    assert await _money(docs) == ({"received": "100.00", "sent": "40.00"}, ["100.00", "40.00", "60.00"])
    assert _listed(await _payments_page(docs, "&tab=received")) == [("MEMO-1", "$100.00")]
    assert _listed(await _payments_page(docs, "&tab=sent")) == [("MEMO-1", "$40.00")]


@pytest.mark.asyncio
async def test_what_a_migration_settled_without_cash_moves_none():
    settled = {"amount": 100, "refunded": 10, "refund_date": "2026-01-05"}
    docs = [_doc("INV-1", "invoice", [{**settled, "method": "starting_balance"}, {**settled, "method": "withholding"}]),
            _doc("BILL-1", "bill", [{**settled, "method": "debit_note"}])]
    html = await _payments_page(docs)
    assert _cards(html) == {"received": "0.00", "sent": "0.00"}
    assert _chips(html) == ["0.00", "0.00", "0.00"]
    assert len(_listed(html)) == 3
    for tab in ("received", "sent"):
        assert _listed(await _payments_page(docs, f"&tab={tab}")) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["refund", "cash"])
async def test_a_cash_refund_on_a_customers_credit_note_is_sent(method):
    docs = [_doc("CN-1", "credit_note", [{"amount": 50, "method": method}])]
    assert await _money(docs) == ({"received": "0.00", "sent": "50.00"}, ["0.00", "50.00", "50.00"])


@pytest.mark.asyncio
async def test_a_voided_payment_is_in_no_total_and_has_no_refund_row():
    docs = [_doc("INV-1", "invoice", [{"amount": 100, "status": "voided", "refunded": 30,
                                       "refund_date": "2026-01-05"}, {"amount": 5}])]
    html = await _payments_page(docs)
    assert _cards(html) == {"received": "5.00", "sent": "0.00"}
    assert _chips(html) == ["5.00", "0.00", "5.00"]
    assert len(_listed(html)) == 2


@pytest.mark.asyncio
async def test_the_filters_come_before_the_cards_the_tab_before_the_footer_and_the_page_last():
    docs = [_doc("INV-1", "invoice", [{"amount": 100}, {"amount": 50, "payment_date": "2026-01-03"},
                                      {"amount": 7, "method": "transfer"}]),
            _doc("BILL-1", "bill", [{"amount": 20}]), _doc("INV-THB", "invoice", [{"amount": 9}], "THB")]
    html = await _payments_page(docs, "&method=cash&tab=received&per_page=1&page=2")
    assert _cards(html) == {"received": "150.00", "sent": "20.00"}
    assert _chips(html) == ["150.00", "0.00", "150.00"]
    assert _listed(html) == [("INV-1", "$100.00")]
    assert "INV-THB" in html  # named on every page, though its own row is on another
