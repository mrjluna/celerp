# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""ACC-013: posting a manual journal entry lands on the journal with that entry on screen
and marked, whether the form was opened from the journal (carrying its range) or directly,
and however far back the entry's date is."""
from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from urllib.parse import parse_qs, quote_plus, urlsplit

import pytest
from bs4 import BeautifulSoup

from ui.api_client import _flatten_company
from ui.components.journal import entry_anchor
from ui.routes.reports import _resolve_preset

pytestmark = pytest.mark.asyncio


def _form(ts: str, memo: str, **extra) -> dict:
    return {"ts": ts, "memo": memo, "idempotency_token": uuid.uuid4().hex,
            "account_0": "6200", "debit_0": "7", "credit_0": "",
            "account_1": "1111", "debit_1": "", "credit_1": "7", **extra}


async def _post_and_follow(ui, form: dict) -> tuple[dict, str]:
    r = await ui.post("/accounting/journal/new", data=form)
    assert r.status_code == 303, r.text
    location = r.headers["location"]
    query = {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}
    page = await ui.get(location.split("#")[0])
    assert page.status_code == 200, page.text
    return query, page.text


def _posted_row(body: str) -> str:
    start = body.find('id="journal-posted-entry"')
    assert start != -1, "no row is marked as the entry just posted"
    return body[start:body.find("</tr>", start)]


async def test_a_prior_year_entry_posted_from_the_form_opened_directly_is_on_screen(owner_ui):
    """Opened directly the form carries no range, and the journal's own default is this fiscal
    year: the redirect names a range that holds the entry, so it is not lost behind the default."""
    ts = (date.today() - timedelta(days=400)).isoformat()
    query, body = await _post_and_follow(owner_ui, _form(ts, "Prior year adjustment"))
    assert "Prior year adjustment" in _posted_row(body)
    assert query["from"] <= ts <= query["to"] and query.get("entry"), query


async def test_an_entry_dated_this_fiscal_year_lands_on_the_journal_default_view(owner_ui):
    """Opened directly with an entry inside This FY, the journal's own default already holds it:
    the redirect names no range, so the reader lands on This FY, the entry's row marked."""
    company = _flatten_company((await owner_ui.api.get("/companies/me")).json())
    fy_from, fy_to = _resolve_preset("this_fy", company)
    query, body = await _post_and_follow(owner_ui, _form(fy_from, "This year adjustment"))
    assert "from" not in query and "to" not in query and query.get("entry"), query
    assert re.search(r'<a href="/accounting\?preset=this_fy[^"]*" class="preset-btn preset-btn--active', body)
    assert "This year adjustment" in _posted_row(body)


async def test_an_entry_posted_from_the_journal_keeps_its_range_widened_to_the_date(owner_ui):
    """Opened from the journal's New entry button the form carries the journal's range; the
    landing keeps it, widened only as far as the entry's date."""
    query, body = await _post_and_follow(owner_ui, _form(
        "2026-03-10", "Carried range entry", date_from="2026-04-01", date_to="2026-06-30"))
    assert (query["from"], query["to"]) == ("2026-03-10", "2026-06-30"), query
    assert "Carried range entry" in _posted_row(body)


async def test_a_failed_company_read_posts_nothing_and_keeps_the_form(owner_ui, monkeypatch):
    """Opened directly, the landing needs the company's This FY window. It is read before the
    entry posts, so a failed read refuses the post on the form with what was typed kept: never
    an error page for an entry that did post."""
    from ui import api_client
    from ui.api_client import APIError
    from ui.i18n import t

    async def unreadable(token):
        raise APIError(503, "company store unavailable")

    monkeypatch.setattr(api_client, "get_company", unreadable)
    ts = (date.today() - timedelta(days=400)).isoformat()
    r = await owner_ui.post("/accounting/journal/new", data=_form(ts, "Unconfirmed adjustment"))
    assert r.status_code == 200, r.text
    assert t("error.company_settings_unavailable") in r.text.replace("&#x27;", "'")
    assert 'value="Unconfirmed adjustment"' in r.text
    monkeypatch.undo()
    journal = (await owner_ui.api.get("/accounting/journal")).json()
    assert not [e for e in journal["entries"] if e.get("memo") == "Unconfirmed adjustment"]


async def _posted(ui, ts: str, memo: str) -> str:
    """Post an entry from the form: the id its landing address names."""
    r = await ui.post("/accounting/journal/new", data=_form(ts, memo, date_from="2026-03-01", date_to="2026-03-31"))
    assert r.status_code == 303, r.text
    return parse_qs(urlsplit(r.headers["location"]).query)["entry"][0]


_MARCH = "/accounting?tab=journal&from=2026-03-01&to=2026-03-31"


def _entry_rows(body: str):
    soup = BeautifulSoup(body, "html.parser")
    return soup, [tr for tr in soup.select("#journal-table tbody tr") if tr.select_one("td.cell--note span")]


async def test_an_entry_behind_newer_ones_opens_on_the_older_page_that_holds_it(owner_ui):
    """Section 3, point 15: the entry's address opens the page that holds it, not the newest. The
    row is the posted mark the page scrolls to (its id), so its permanent anchor sits inside its
    heading cell; every other entry keeps the anchor on its row."""
    oldest, middle, newest = [await _posted(owner_ui, f"2026-03-{day}", f"Entry of the {day}th")
                              for day in (10, 11, 12)]
    page = await owner_ui.get(f"{_MARCH}&limit=1&entry={quote_plus(oldest)}")
    assert page.status_code == 200, page.text
    soup, _ = _entry_rows(page.text)
    row = soup.select_one("#journal-posted-entry")
    assert row is not None and row.name == "tr" and "journal-row--posted" in row["class"]
    assert "Entry of the 10th" in row.get_text() and "Entry of the 11th" not in page.text
    anchor = row.select_one(f'td span[id="{entry_anchor(oldest)}"]')
    assert anchor is not None, "the posted row lost its permanent anchor"
    assert len(soup.select(f'[id="{entry_anchor(oldest)}"]')) == 1
    # Newest first, one a page: the oldest of three is page 3, and the pager says so.
    current = soup.select_one("#journal-pager [aria-current=page]")
    assert current is not None and current.get_text(strip=True) == "3"
    assert "offset=2" in current["href"] and "limit=1" in current["href"]

    # An entry nobody asked for keeps its anchor on its own row, and no row is marked.
    first = await owner_ui.get(f"{_MARCH}&limit=1")
    soup, _ = _entry_rows(first.text)
    assert soup.select_one("#journal-posted-entry") is None
    assert soup.select_one(f'tr[id="{entry_anchor(newest)}"]') is not None
    assert middle not in first.text


async def test_a_void_under_a_status_filter_refreshes_the_pager_count_table_and_totals_together(owner_ui):
    """Section 3, point 15 (review item 13a): voiding under Status = Posted takes the entry out of
    the view, so the answer carries the table without it and, out of band, the totals and the
    pager counted over the entries left."""
    ids = [await _posted(owner_ui, f"2026-03-{day}", f"Entry of the {day}th") for day in (10, 11, 12)]
    before = await owner_ui.get(f"{_MARCH}&status=posted&limit=2")
    soup, rows = _entry_rows(before.text)
    assert len(rows) == 2 and len(soup.select("#journal-pager a.page-btn[href*='offset=2']")) >= 1
    # The toolbar's own void address carries the view the answer has to re-read.
    import html as _html
    void_url = _html.unescape(re.search(r"/accounting/journal/bulk-void\?[^\"'\\ <]+", before.text).group(0))
    view = {k: v[0] for k, v in parse_qs(urlsplit(void_url).query).items()}
    assert (view["status"], view["limit"], view.get("offset", "0")) == ("posted", "2", "0"), void_url

    r = await owner_ui.post(void_url, data={"selected": ids[2], "reason": "Entered twice"},
                            headers={"HX-Request": "true"})
    assert r.status_code == 200, r.text
    soup, rows = _entry_rows(r.text)
    # The table: the two entries still posted, the voided one gone from the filtered view.
    shown = " ".join(row.get_text(" ", strip=True) for row in rows)
    assert len(rows) == 2 and "Entry of the 10th" in shown and "Entry of the 11th" in shown
    assert "Entry of the 12th" not in r.text
    # The pager, out of band: two entries fill one page, so no second page is offered.
    pager = soup.select_one("#journal-pager")
    assert pager is not None and pager.get("hx-swap-oob") == "true"
    assert not pager.select("[href*='offset=2']")
    # The totals, out of band, over the same two entries (7.00 each side per entry).
    totals = soup.select_one("[hx-swap-oob=true]:not(#journal-pager)")
    assert totals is not None and "14.00" in totals.get_text() and "21.00" not in totals.get_text()
    # The count the pager states is the count of the rows the API now answers for the view.
    data = (await owner_ui.api.get("/accounting/journal", params={
        "date_from": "2026-03-01", "date_to": "2026-03-31", "status": "posted", "limit": 2, "offset": 0})).json()
    assert data["total_entries"] == 2 == len(data["entries"])
