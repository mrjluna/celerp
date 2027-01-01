# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""Every list page follows one standard (GEN-093 to GEN-096): a breadcrumb above the title, a
footer that pages with Rows per page on the left, the range in the middle and the page buttons on
the right, status cards with a count and a value, and a Columns button at the right end of the
filter bar."""
from __future__ import annotations

import re

import httpx
import pytest
from bs4 import BeautifulSoup

from test_helpers import register_admin
from ui.i18n import t


def _h(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture
def ui(monkeypatch):
    """The UI as the browser reaches it, rendering from the real API: ui(token) is a client."""
    import celerp.main
    import ui.api_client as api
    from ui.app import app as ui_app

    def make(token=None, *, timeout=10.0, follow_redirects=True, bulk=False, headers=None):
        merged = {**(headers or {}), **({"Authorization": f"Bearer {token}"} if token else {})}
        return httpx.AsyncClient(base_url="http://api", headers=merged, timeout=timeout,
                                 transport=httpx.ASGITransport(app=celerp.main.app), follow_redirects=follow_redirects)

    monkeypatch.setattr(api, "_local_client", make)
    return lambda tok: httpx.AsyncClient(transport=httpx.ASGITransport(app=ui_app), base_url="http://ui",
                                         cookies={"celerp_token": tok})


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


async def _invoice(client, tok, amount: float = 100.0, *, finalize: bool = True) -> str:
    r = await client.post("/crm/contacts", json={"name": "List Co", "contact_type": "customer"}, headers=_h(tok))
    assert r.status_code in (200, 201), r.text
    r = await client.post("/docs", json={"doc_type": "invoice", "contact_id": r.json()["id"], "line_items": [
        {"name": "Service", "quantity": 1, "unit_price": amount, "line_total": amount}], "total": amount}, headers=_h(tok))
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    if finalize:
        assert (await client.post(f"/docs/{eid}/finalize", json={}, headers=_h(tok))).status_code == 200
    return eid


async def _quotation(client, tok, **body) -> str:
    r = await client.post("/lists", json={"list_type": "quotation", "contact_name": "Ann", "line_items": [
        {"name": "Ring", "quantity": 1, "unit_price": 10.0, "line_total": 10.0}], "total": 10.0, **body},
        headers=_h(tok))
    assert r.status_code == 200, r.text
    return r.json()["id"]


# The list pages of the standard, and the dashboard and Reconcile, which had no breadcrumb.
_CRUMB_PAGES = ["/dashboard", "/inventory", "/docs?type=invoice", "/lists?type=quotation",
                "/docs?type=purchase_order", "/docs?type=bill", "/contacts/customers", "/contacts/vendors",
                "/payments", "/accounting/reconcile/start"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _CRUMB_PAGES)
async def test_every_list_page_has_one_breadcrumb_above_its_title(client, ui, path):
    tok = await register_admin(client)
    async with ui(tok) as c:
        r = await c.get(path)
        assert r.status_code == 200, r.text
    soup = _soup(r.text)
    crumbs = soup.select(".breadcrumbs")
    assert len(crumbs) == 1, f"{len(crumbs)} breadcrumbs on {path}"
    title = soup.select_one(".page-title").get_text(strip=True)
    # The breadcrumb comes before the title in the page.
    assert crumbs[0].find_next(class_="page-title") is not None
    assert crumbs[0].select_one(".breadcrumb-current").get_text(strip=True) == title
    if path != "/dashboard":
        first = crumbs[0].select_one("a.breadcrumb-link")
        assert first is not None and first["href"] == "/dashboard"
        assert first.get_text(strip=True) == t("nav.dashboard")


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/finance/company-details", "/settings/sales"])
async def test_pages_that_had_a_breadcrumb_keep_one(client, ui, path):
    tok = await register_admin(client)
    async with ui(tok) as c:
        r = await c.get(path)
        assert r.status_code == 200
    assert len(_soup(r.text).select(".breadcrumbs")) == 1


def _pager(html: str):
    pager = _soup(html).select_one("[data-list-fill] .list-footer .pagination")
    assert pager is not None, "no pager in the pinned footer"
    return pager


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/docs?type=invoice", "/payments?preset=all"])
async def test_the_footer_pages_with_rows_per_page_left_range_middle_buttons_right(client, ui, path):
    tok = await register_admin(client)
    eid = await _invoice(client, tok)
    r = await client.post(f"/docs/{eid}/payment", json={"amount": 100.0, "method": "cash", "bank_account": "1111",
                                                        "payment_date": "2026-01-15"}, headers=_h(tok))
    assert r.status_code in (200, 201), r.text
    async with ui(tok) as c:
        r = await c.get(path)
        assert r.status_code == 200
    parts = [child for child in _pager(r.text).children if getattr(child, "name", None)]
    assert [p.name for p in parts] == ["select", "span", "div"], parts
    assert "per-page-select" in parts[0]["class"] and "page-count" in parts[1]["class"]
    assert "page-buttons" in parts[2]["class"] and parts[2].select(".page-btn")
    options = parts[0].select("option")
    assert [o.get_text(strip=True) for o in options] == [t("table.per_page_option", n=n) for n in (20, 50, 100)]
    assert options[1].has_attr("selected")


@pytest.mark.asyncio
async def test_payments_page_by_the_rows_per_page(client, ui):
    tok = await register_admin(client)
    for amount in (10.0, 20.0, 30.0):
        eid = await _invoice(client, tok, amount)
        r = await client.post(f"/docs/{eid}/payment", json={"amount": amount, "method": "cash", "bank_account": "1111",
                                                            "payment_date": "2026-01-15"}, headers=_h(tok))
        assert r.status_code in (200, 201), r.text
    async with ui(tok) as c:
        r = await c.get("/payments?preset=all&per_page=2")
        assert r.status_code == 200
        rows = _soup(r.text).select("#payments-table tbody tr.data-row")
        assert len(rows) == 2
        assert t("table.page_range", first="1", last="2", total="3") in _pager(r.text).get_text(" ", strip=True)
        r = await c.get("/payments?preset=all&per_page=2&page=2")
        assert len(_soup(r.text).select("#payments-table tbody tr.data-row")) == 1


def _cards(html: str) -> list[tuple[str, str, str | None]]:
    out = []
    for card in _soup(html).select("a.status-card"):
        total = card.select_one(".status-card-total")
        out.append((card.select_one(".status-card-label").get_text(strip=True),
                    card.select_one(".status-card-count").get_text(strip=True),
                    total.get_text(strip=True) if total else None))
    return out


@pytest.mark.asyncio
async def test_inventory_cards_show_a_count_and_the_stock_value_at_cost(client, ui):
    tok = await register_admin(client)
    for sku, qty, cost in (("CARD-1", 2, 30.0), ("CARD-2", 1, 12.5)):
        r = await client.post("/items", json={"sku": sku, "name": sku, "quantity": qty, "cost_total": cost,
                                              "sell_by": "piece"}, headers=_h(tok))
        assert r.status_code in (200, 201), r.text
    valuation = (await client.get("/items/valuation", headers=_h(tok))).json()
    assert valuation["card_costs"].get("available") == valuation["card_costs"][""] == valuation["cost_total"]
    async with ui(tok) as c:
        r = await c.get("/inventory")
        assert r.status_code == 200
    cards = {card[0]: card for card in _cards(r.text)}
    every, available = cards[t("inventory.all_but_past")], cards[t("chip.available")]
    assert every[1] == str(valuation["total_scoped_count"]) == str(valuation["card_counts"][""])
    assert available[1] == str(valuation["count_by_status"]["available"]) == str(valuation["card_counts"]["available"])
    # The All card and Available value the stock at cost, and say so; the new items are drafts, not stock yet.
    at_cost = t("inventory.at_cost")
    assert every[2] == available[2] and valuation["cost_total"] in available[2].replace(",", "")
    assert available[2].endswith(at_cost)
    assert cards[t("status.drafts")][1] == "2" and cards[t("status.drafts")][2].endswith("0.00 " + at_cost)
    # Every card carries a value line, so the counts stay level.
    assert all(card[2] is not None for card in cards.values())


@pytest.mark.asyncio
async def test_quotation_cards_follow_the_standard_set(client, ui):
    tok = await register_admin(client)
    await _quotation(client, tok)  # a draft
    issued = await _quotation(client, tok)
    sent = await _quotation(client, tok)
    void = await _quotation(client, tok)
    to_invoice = await _quotation(client, tok)
    to_memo = await _quotation(client, tok)
    for eid in (issued, sent, void, to_invoice, to_memo):
        assert (await client.post(f"/lists/{eid}/finalize", headers=_h(tok))).status_code == 200
    for eid, target in ((to_invoice, "invoice"), (to_memo, "memo")):
        r = await client.post(f"/lists/{eid}/convert", json={"target_type": target}, headers=_h(tok))
        assert r.status_code == 200, r.text
    assert (await client.post(f"/lists/{sent}/send", json={"idempotency_key": "q-send"}, headers=_h(tok))).status_code == 200
    assert (await client.post(f"/lists/{void}/void", json={"idempotency_key": "q-void"}, headers=_h(tok))).status_code == 200
    async with ui(tok) as c:
        r = await c.get("/lists?type=quotation&preset=all")
        assert r.status_code == 200
        cards = _cards(r.text)
        assert [card[0] for card in cards] == [t("doc.all"), t("status.draft"), t("enum.doc_status.issued"),
                                               t("enum.doc_status.sent"), t("enum.doc_status.accepted"),
                                               t("enum.doc_status.expired"), t("status.converted_to_invoice"),
                                               t("status.converted_to_memo"), t("enum.doc_status.void")]
        counts = {card[0]: card[1] for card in cards}
        assert counts[t("doc.all")] == "4"
        assert counts[t("status.converted_to_invoice")] == counts[t("status.converted_to_memo")] == "1"
        assert counts[t("status.draft")] == "1"
        assert counts[t("enum.doc_status.issued")] == "1"
        assert counts[t("enum.doc_status.sent")] == "1"
        assert counts[t("enum.doc_status.accepted")] == "0"
        assert counts[t("enum.doc_status.expired")] == "0"
        assert counts[t("enum.doc_status.void")] == "1"
        assert all(card[2] is not None for card in cards)
        # A card opens the quotations it counts.
        soup = _soup(r.text)
        link = next(a for a in soup.select("a.status-card")
                    if a.select_one(".status-card-label").get_text(strip=True) == t("enum.doc_status.sent"))
        r = await c.get(link["href"])
        rows = _soup(r.text).select("#list-table tbody tr.data-row")
        assert len(rows) == 1
        link = next(a for a in soup.select("a.status-card")
                    if a.select_one(".status-card-label").get_text(strip=True) == t("enum.doc_status.issued"))
        r = await c.get(link["href"])
        assert len(_soup(r.text).select("#list-table tbody tr.data-row")) == 1
        # Each converted view opens, by the address it always had, the quotation that became that document.
        for key, target, eid in (("status.converted_to_invoice", "invoice", to_invoice),
                                 ("status.converted_to_memo", "memo", to_memo)):
            link = next(a for a in soup.select("a.status-card")
                        if a.select_one(".status-card-label").get_text(strip=True) == t(key))
            assert f"converted_to_type={target}" in link["href"].split("?", 1)[1].split("&")
            opened = _soup((await c.get(link["href"])).text)
            assert [a["href"] for a in opened.select("#list-table tbody tr.data-row a.table-link")] == [f"/lists/{eid}"]
            [active] = opened.select('a.status-card[aria-current="true"]')
            assert active.select_one(".status-card-label").get_text(strip=True) == t(key)


def _card_link(soup: BeautifulSoup, label: str):
    return next(a for a in soup.select("a.status-card") if a.select_one(".status-card-label").get_text(strip=True) == label)


async def _opened(c, link) -> tuple[list[str], list[str]]:
    """(the list ids, the status each row shows) of the page a card's link opens."""
    soup = _soup((await c.get(link["href"] + "&per_page=500")).text)
    rows = soup.select("#list-table tbody tr.data-row")
    return ([r.select_one("a.table-link")["href"].removeprefix("/lists/") for r in rows],
            [r.select_one('td[data-col="status"]').get_text(strip=True) for r in rows])


@pytest.mark.asyncio
async def test_expired_and_accepted_quotation_cards_open_the_quotations_they_count(client, ui, session):
    """A quotation past its valid-until date is on the Expired card, with its value, and on no
    other status card; one the customer accepted stays on Accepted however old its date."""
    import uuid

    from celerp.events.engine import emit_event
    tok = await register_admin(client)

    async def quote(total: float, valid_until: str, send: bool = False) -> str:
        eid = await _quotation(client, tok, total=total, line_items=[
            {"name": "Ring", "quantity": 1, "unit_price": total, "line_total": total}])
        r = await client.patch(f"/lists/{eid}", json={"fields_changed": {"valid_until": {"new": valid_until}}}, headers=_h(tok))
        assert r.status_code == 200, r.text
        assert (await client.post(f"/lists/{eid}/finalize", headers=_h(tok))).status_code == 200
        if send:
            r = await client.post(f"/lists/{eid}/send", json={"sent_via": "manual"}, headers=_h(tok))
            assert r.status_code == 200, r.text
        return eid

    expired, sent_expired = await quote(20, "2020-01-31"), await quote(300, "2020-01-31", send=True)
    accepted = await quote(4000, "2020-01-31", send=True)
    valid = await quote(50000, "2999-01-31")
    company_id = (await client.get("/companies/me", headers=_h(tok))).json()["id"]
    await emit_event(session, company_id=company_id, entity_id=accepted, entity_type="list", event_type="list.updated",
                     data={"fields_changed": {"accepted_at": {"new": "2026-10-24T00:00:00+00:00"}}},
                     actor_id=None, location_id=None, source="api", idempotency_key=uuid.uuid4().hex, metadata_={})
    await session.commit()
    async with ui(tok) as c:
        r = await c.get("/lists?type=quotation&preset=all")
        assert r.status_code == 200
        cards = {card[0]: card for card in _cards(r.text)}
        soup = _soup(r.text)
        for key, ids, value in (("expired", {expired, sent_expired}, "320.00"), ("accepted", {accepted}, "4,000.00"),
                                ("issued", {valid}, "50,000.00"), ("sent", set(), "0.00")):
            label = t(f"enum.doc_status.{key}")
            assert cards[label][1] == str(len(ids)) and cards[label][2].endswith(value), (key, cards[label])
            opened, shown = await _opened(c, _card_link(soup, label))
            assert set(opened) == ids and len(opened) == len(ids), key
            assert set(shown) <= {label}, (key, shown)


@pytest.mark.asyncio
async def test_the_quotation_draft_card_and_its_warning_count_the_same_drafts(client, ui):
    """With no dates chosen the Draft card counts every draft, so the warning counts a draft in
    another currency from before the period too, and the card opens it. Dates the user chose
    bound the card, its warning and the rows it opens alike."""
    from datetime import date, timedelta
    tok = await register_admin(client)
    currency = (await client.get("/companies/me", headers=_h(tok))).json().get("currency") or "USD"
    today = date.today()
    old = await _quotation(client, tok, total=7.0, currency="EUR" if currency != "EUR" else "GBP",
                           issue_date=(today - timedelta(days=900)).isoformat())
    recent = await _quotation(client, tok, total=10.0)
    issued = await _quotation(client, tok)
    assert (await client.post(f"/lists/{issued}/finalize", headers=_h(tok))).status_code == 200
    async with ui(tok) as c:
        r = await c.get("/lists?type=quotation")
        assert r.status_code == 200
        draft = {card[0]: card for card in _cards(r.text)}[t("status.draft")]
        assert draft[1] == "2" and draft[2].endswith("10.00")
        assert t("chip.not_in_totals", n=1) in _soup(r.text).select_one("#list-cards").get_text()
        opened, _shown = await _opened(c, _card_link(_soup(r.text), t("status.draft")))
        assert set(opened) == {old, recent}
        # Dates that leave the old draft out leave it out of the card, the warning and the rows.
        chosen = f"/lists?type=quotation&from={(today - timedelta(days=30)).isoformat()}&to={(today + timedelta(days=2)).isoformat()}"
        r = await c.get(chosen)
        assert r.status_code == 200
        draft = {card[0]: card for card in _cards(r.text)}[t("status.draft")]
        assert draft[1] == "1" and draft[2].endswith("10.00")
        assert "not in the totals" not in _soup(r.text).select_one("#list-cards").get_text()
        opened, _shown = await _opened(c, _card_link(_soup(r.text), t("status.draft")))
        assert opened == [recent]


@pytest.mark.asyncio
async def test_a_quotations_page_has_no_type_dropdown(client, ui):
    tok = await register_admin(client)
    async with ui(tok) as c:
        r = await c.get("/lists?type=quotation")
        soup = _soup(r.text)
        assert soup.select_one("#list-filters select[name=type]") is None
        assert soup.select_one('#list-filters input[type=hidden][name=type]')["value"] == "quotation"
        # The page of every list type keeps the dropdown.
        r = await c.get("/lists")
        assert _soup(r.text).select_one("#list-filters select[name=type]") is not None


@pytest.mark.asyncio
async def test_both_kinds_of_quotation_are_reachable_from_quotations(client, ui):
    """A quotation stored as a list and one stored as a document each have a page, and the two
    pages link to each other with the search and dates of the page they are on."""
    tok = await register_admin(client)
    in_list = await _quotation(client, tok)
    r = await client.post("/docs", headers=_h(tok), json={"doc_type": "quotation", "contact_name": "Ann", "line_items": [
        {"name": "Ring", "quantity": 1, "unit_price": 10.0, "line_total": 10.0}], "total": 10.0})
    assert r.status_code == 200, r.text
    as_doc = r.json()["id"]
    assert (await client.post(f"/docs/{as_doc}/finalize", headers=_h(tok))).status_code == 200
    assert (await client.post(f"/lists/{in_list}/finalize", headers=_h(tok))).status_code == 200

    def records(html: str) -> set[str]:
        return {a["href"] for a in _soup(html).select("tr.data-row a.table-link")}

    async with ui(tok) as c:
        documents = await c.get("/docs?type=quotation&preset=all", follow_redirects=False)
        assert documents.status_code == 200
        lists = await c.get("/lists?type=quotation&preset=all")
        assert f"/docs/{as_doc}" in records(documents.text) and f"/lists/{in_list}" not in records(documents.text)
        assert f"/lists/{in_list}" in records(lists.text) and f"/docs/{as_doc}" not in records(lists.text)
        for page, other, record in ((documents, "/lists", f"/lists/{in_list}"), (lists, "/docs", f"/docs/{as_doc}")):
            [link] = _soup(page.text).select(".other-quotations a")
            assert link["href"] == f"{other}?type=quotation&preset=all"
            assert record in records((await c.get(link["href"])).text)
        # The live search sends the link again with the words searched for.
        for path, other in (("/docs/search", "/lists"), ("/lists/search", "/docs")):
            [link] = _soup((await c.get(f"{path}?type=quotation&q=Ann&from=2026-01-01&to=2026-12-31")).text).select(
                ".other-quotations a")
            assert link["href"] == f"{other}?type=quotation&q=Ann&from=2026-01-01&to=2026-12-31"
        # No other list has a second page to link to.
        assert not _soup((await c.get("/docs?type=invoice")).text).select(".other-quotations")


@pytest.mark.asyncio
@pytest.mark.parametrize("path, table", [("/docs?type=invoice", "docs"), ("/lists?type=quotation", "lists"),
                                         ("/docs?type=purchase_order&view=drafts", "docs"), ("/payments?preset=all", "payments")])
async def test_columns_sits_at_the_right_end_of_the_filter_bar(client, ui, path, table):
    tok = await register_admin(client)
    await _invoice(client, tok)
    issued = await _quotation(client, tok)
    assert (await client.post(f"/lists/{issued}/finalize", headers=_h(tok))).status_code == 200
    # A draft purchase order: the drafts view lists it whatever its date.
    r = await client.post("/docs", json={"doc_type": "purchase_order", "contact_name": "Vend", "line_items": [
        {"name": "Part", "quantity": 1, "unit_price": 5.0, "line_total": 5.0}], "total": 5.0}, headers=_h(tok))
    assert r.status_code == 200, r.text
    async with ui(tok) as c:
        r = await c.get(path)
        assert r.status_code == 200
    soup = _soup(r.text)
    toolbar = soup.select_one(".list-toolbar")
    last = [child for child in toolbar.children if getattr(child, "name", None)][-1]
    assert "column-manager-row" in last["class"]
    assert last.select_one("#col-mgr-btn").get_text(strip=True) == t("btn.columns")
    # The menu names the columns the table shows, each tied to its header by key.
    keys = [i["value"] for i in last.select("#col-mgr-menu input[type=checkbox]")]
    headers = [th["data-key"] for th in soup.select("table.data-table thead th[data-key]")]
    assert keys and set(keys) <= set(headers), (keys, headers)
    # Its setup saves under the page's own table name, one per page whatever the type shown, so
    # a user's setups stay well inside the cap.
    assert f'"table": "{table}"' in r.text.replace("&quot;", '"'), table
    r = await client.patch("/companies/me/column-prefs", json={"prefs": {table: {"order": keys[::-1]}}}, headers=_h(tok))
    assert r.status_code == 200, r.text


# GEN-097: an empty value reads as a muted "Not set"; a zero stays a zero.
def test_an_empty_table_value_is_the_empty_mark_and_a_zero_is_a_value():
    from fasthtml.common import to_xml
    from ui.components.table import EMPTY, format_cell
    assert 'class="cell-empty cell-unset"' in to_xml(format_cell(None))
    assert 'class="cell-empty cell-unset"' in to_xml(format_cell("", "date"))
    assert format_cell(0, "money", "USD") == "$0.00"
    assert format_cell("Ann") == "Ann"
    assert EMPTY not in format_cell(0, "money", "USD")


def test_the_empty_mark_reads_not_set_in_a_muted_colour():
    from pathlib import Path
    css = Path(__file__).resolve().parents[1].joinpath("ui/static/app.css").read_text()
    assert re.search(r"\.cell-unset::after \{ content: var\(--not-set, \"--\"\); [^}]*color: var\(--c-text2\)", css)
    # A "does not apply" mark keeps its dashes: only a value the user can set reads "Not set".
    assert not re.search(r"^\.cell-empty::after", css, re.M)


def _empty_cells(soup, selector: str) -> list:
    return [td for td in soup.select(selector) if td.select_one(".cell-unset")]


@pytest.mark.asyncio
async def test_empty_values_read_not_set_on_customers_a_customer_company_details_and_invoices(client, ui):
    tok = await register_admin(client)
    r = await client.post("/crm/contacts", json={"name": "Blank Fields Ltd", "contact_type": "customer"}, headers=_h(tok))
    assert r.status_code in (200, 201), r.text
    blank = r.json()["id"]
    await _invoice(client, tok)  # no due date
    async with ui(tok) as c:
        pages = {path: (await c.get(path)) for path in
                 ("/contacts/customers", f"/contacts/{blank}", "/finance/company-details", "/docs?type=invoice")}
    for path, r in pages.items():
        assert r.status_code == 200, (path, r.text[:300])
        soup = _soup(r.text)
        main = soup.select_one("#main-content")
        assert f'--not-set:"{t("doc.not_set")}"' in main.get("style", ""), path
    customers = _soup(pages["/contacts/customers"].text)
    row = next(tr for tr in customers.select("tr.data-row") if "Blank Fields Ltd" in tr.get_text())
    assert _empty_cells(row, "td"), row
    assert _empty_cells(_soup(pages[f"/contacts/{blank}"].text), "td.cell--clickable")
    assert _empty_cells(_soup(pages["/finance/company-details"].text), "td.cell--clickable")
    invoices = _soup(pages["/docs?type=invoice"].text)
    assert _empty_cells(invoices, "#doc-table td[data-col=due]")
    assert not _empty_cells(invoices, "#doc-table td[data-col=total]")
