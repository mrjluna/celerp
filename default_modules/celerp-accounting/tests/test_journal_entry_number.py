# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: MIT
"""ACC-004: every journal entry carries a readable number, derived from the ledger and never stored.

A document's entry reads as the document's own number (a second entry for the same document
gets -2, -3 in the order they were made); any other entry reads JE-nnnnn, its place among the
company's other entries. The number is the same every time it is asked for, whatever is posted
later or back-dated, unique within a company, and the search finds an entry by it or by its
old id."""

from __future__ import annotations

import re
import uuid

import pytest

from test_journal_gl_soa import _h, _invoice, _journal, _post_manual_je, _reg

_PLAIN = re.compile(r"JE-\d{5}")


async def _manual(client, tok, ts, memo):
    r = await _post_manual_je(client, tok, [
        {"account": "1120", "debit": 10.0, "credit": 0},
        {"account": "4100", "debit": 0, "credit": 10.0}], ts=ts, memo=memo)
    assert r.status_code == 200, r.text
    return r.json()["je_id"]


async def _numbers(client, tok, **params) -> dict[str, str]:
    data = await _journal(client, tok, **{"date_from": "2000-01-01", **params})
    assert all(e["entry_no"] for e in data["entries"])
    return {e["je_id"]: e["entry_no"] for e in data["entries"]}


@pytest.mark.asyncio
async def test_plain_entries_read_je_numbers_in_the_order_they_were_made(client):
    tok = await _reg(client)
    first = await _manual(client, tok, "2026-03-01", "first")
    second = await _manual(client, tok, "2026-01-01", "back-dated, made second")
    numbers = await _numbers(client, tok)
    assert _PLAIN.fullmatch(numbers[first]) and _PLAIN.fullmatch(numbers[second])
    assert int(numbers[second][3:]) == int(numbers[first][3:]) + 1


@pytest.mark.asyncio
async def test_a_number_never_changes_when_more_is_posted(client):
    tok = await _reg(client)
    first = await _manual(client, tok, "2026-03-01", "first")
    before = await _numbers(client, tok)
    await _manual(client, tok, "2025-01-01", "older date, made later")
    inv = await _invoice(client, tok)
    assert (await client.post(f"/docs/{inv}/finalize", headers=_h(tok))).status_code == 200
    after = await _numbers(client, tok)
    assert {k: after[k] for k in before} == before
    assert after[first] == before[first]
    # Asking for a narrower window does not renumber what is left in it.
    window = await _numbers(client, tok, date_from="2026-03-01", date_to="2026-03-31")
    assert window[first] == before[first]


@pytest.mark.asyncio
async def test_a_documents_entries_read_as_the_document_number(client):
    tok = await _reg(client)
    inv = await _invoice(client, tok, total=120.0)
    assert (await client.post(f"/docs/{inv}/finalize", headers=_h(tok))).status_code == 200
    ref = (await client.get(f"/docs/{inv}", headers=_h(tok))).json()["ref_id"]
    pay = await client.post(f"/docs/{inv}/payment", headers=_h(tok), json={
        "payment_date": "2026-02-10", "amount": 120.0, "method": "transfer", "bank_account": "1111"})
    assert pay.status_code == 200, pay.text
    data = await _journal(client, tok, date_from="2000-01-01")
    mine = [e for e in data["entries"] if (e["source_doc"] or {}).get("doc_id") == inv]
    assert sorted(e["entry_no"] for e in mine) == [ref, f"{ref}-2"]
    # The document's own page of entries carries the same numbers.
    by_doc = (await client.get(f"/accounting/journal/by-doc/{inv}", headers=_h(tok))).json()["entries"]
    assert sorted(e["entry_no"] for e in by_doc) == [ref, f"{ref}-2"]


@pytest.mark.asyncio
async def test_numbers_are_unique_in_a_company_and_kept_by_a_void(client):
    tok = await _reg(client)
    ids = [await _manual(client, tok, "2026-01-05", f"m{i}") for i in range(3)]
    for _ in range(2):
        inv = await _invoice(client, tok)
        assert (await client.post(f"/docs/{inv}/finalize", headers=_h(tok))).status_code == 200
    before = await _numbers(client, tok)
    assert len(set(before.values())) == len(before)
    r = await client.post(f"/accounting/journal-entries/{ids[0]}/void", headers=_h(tok), json={"reason": "typo"})
    assert r.status_code == 200, r.text
    after = await _numbers(client, tok)
    assert after == before and len(set(after.values())) == len(after)


@pytest.mark.asyncio
async def test_a_piece_of_an_internal_id_finds_nothing(client):
    """Only a whole internal id finds its entry: a fragment of one (an amount like -5 typed
    into the box, part of a uuid) must not match ids the reader never sees."""
    tok = await _reg(client)
    entry = await _manual(client, tok, "2026-01-05", "findable")
    fragment = entry.split(":")[-1][9:18]  # the uuid's middle groups, e.g. "-4a1b-9c2"
    found = await _journal(client, tok, date_from="2000-01-01", q=fragment)
    assert found["entries"] == [], fragment
    found = await _journal(client, tok, date_from="2000-01-01", q="je:manual")
    assert found["entries"] == []


@pytest.mark.asyncio
async def test_the_search_finds_an_entry_by_its_number_or_its_old_id(client):
    tok = await _reg(client)
    entry = await _manual(client, tok, "2026-01-05", "findable")
    await _manual(client, tok, "2026-01-06", "other")
    number = (await _numbers(client, tok))[entry]
    for term in (number, number.lower(), entry, entry.upper()):
        found = await _journal(client, tok, date_from="2000-01-01", q=term)
        assert [e["je_id"] for e in found["entries"]] == [entry], term


@pytest.mark.asyncio
async def test_numbers_are_counted_per_company(client, session):
    from celerp.services.auth import decode_access_token
    from celerp_accounting.routes import _je_ordinals

    tok = await _reg(client)
    entry = await _manual(client, tok, "2026-01-05", "mine")
    company = uuid.UUID(str(decode_access_token(tok)["company_id"]))
    assert entry in await _je_ordinals(session, company)
    assert await _je_ordinals(session, uuid.uuid4()) == {}


async def _finalized(client, tok, number=None, total=100.0) -> tuple[str, str]:
    """A supplier bill (a bill keeps the number it has when it is finalized), given ``number``
    while still a draft, then finalized: its id and number."""
    r = await client.post("/docs", headers=_h(tok), json={
        "doc_type": "bill", "contact_id": "contact:1", "issue_date": "2026-02-01",
        "line_items": [{"name": "Rent", "quantity": 1, "unit_price": total, "line_total": total}],
        "subtotal": total, "tax": 0.0, "total": total})
    assert r.status_code == 200, r.text
    bill = r.json()["id"]
    if number:
        await _rename(client, tok, bill, number)
    r = await client.post(f"/docs/{bill}/finalize", headers=_h(tok))
    assert r.status_code == 200, r.text
    return bill, (await client.get(f"/docs/{bill}", headers=_h(tok))).json()["ref_id"]


async def _rename(client, tok, doc_id, number) -> None:
    r = await client.post(f"/docs/{doc_id}/renumber", headers=_h(tok), json={"ref_id": number})
    assert r.status_code == 200, r.text
    assert r.json()["ref_id"] == number


async def _pay(client, tok, doc_id, amount) -> None:
    r = await client.post(f"/docs/{doc_id}/payment", headers=_h(tok), json={
        "payment_date": "2026-02-10", "amount": amount, "method": "transfer", "bank_account": "1111"})
    assert r.status_code == 200, r.text


async def _by_document(client, tok) -> dict[str, list[str]]:
    """{document: the numbers of its entries}, as the whole journal reads them."""
    out: dict[str, list[str]] = {}
    for e in (await _journal(client, tok, date_from="2000-01-01"))["entries"]:
        if e["source_doc"]:
            out.setdefault(e["source_doc"]["doc_id"], []).append(e["entry_no"])
    return out


async def _same_everywhere(client, tok, numbers: dict[str, str]) -> None:
    """``numbers`` (the whole journal's) are each entry's own, and every other reading of the
    journal gives the same: one entry a page, a filtered page, each document's own entries and
    a search by the number."""
    assert len(set(numbers.values())) == len(numbers), sorted(numbers.values())
    paged: dict[str, str] = {}
    for offset in range(len(numbers)):
        page = await _journal(client, tok, date_from="2000-01-01", limit=1, offset=offset)
        paged.update({e["je_id"]: e["entry_no"] for e in page["entries"]})
    assert paged == numbers
    whole = await _journal(client, tok, date_from="2000-01-01")
    for status in ("posted", "voided"):
        kept = await _journal(client, tok, date_from="2000-01-01", status=status, limit=2)
        assert all(numbers[e["je_id"]] == e["entry_no"] for e in kept["entries"])
    for doc_id in {e["source_doc"]["doc_id"] for e in whole["entries"] if e["source_doc"]}:
        by_doc = (await client.get(f"/accounting/journal/by-doc/{doc_id}", headers=_h(tok))).json()["entries"]
        assert by_doc and all(numbers[e["je_id"]] == e["entry_no"] for e in by_doc)
    for je_id, number in numbers.items():
        found = await _journal(client, tok, date_from="2000-01-01", q=number)
        assert {e["je_id"]: e["entry_no"] for e in found["entries"]}.get(je_id) == number, number
        assert all(numbers[e["je_id"]] == e["entry_no"] for e in found["entries"])


@pytest.mark.asyncio
async def test_a_renamed_documents_entries_keep_the_numbers_they_had(client):
    """An entry reads as the number its document had when the entry was made: renaming the
    document leaves it alone, and only what is posted afterwards reads as the new number."""
    tok = await _reg(client)
    inv = await _invoice(client, tok, total=120.0)
    assert (await client.post(f"/docs/{inv}/finalize", headers=_h(tok))).status_code == 200
    ref = (await client.get(f"/docs/{inv}", headers=_h(tok))).json()["ref_id"]
    manual = await _manual(client, tok, "2026-01-05", "to void")
    before = await _numbers(client, tok)
    first = next(je_id for je_id, number in before.items() if number == ref)
    await _rename(client, tok, inv, "REN-77")
    assert await _numbers(client, tok) == before
    await _pay(client, tok, inv, 120.0)
    after = await _numbers(client, tok)
    assert {k: after[k] for k in before} == before and after[first] == ref
    assert sorted(set(after.values()) - set(before.values())) == ["REN-77-2"]
    await _same_everywhere(client, tok, after)
    # The old number still finds its entry, and a void changes no number.
    found = await _journal(client, tok, date_from="2000-01-01", q=ref)
    assert first in [e["je_id"] for e in found["entries"]]
    r = await client.post(f"/accounting/journal-entries/{manual}/void", headers=_h(tok), json={"reason": "typo"})
    assert r.status_code == 200, r.text
    assert await _numbers(client, tok) == after
    await _same_everywhere(client, tok, after)


@pytest.mark.asyncio
async def test_a_document_renamed_to_a_manual_entrys_number_does_not_share_it(client):
    """JE-nnnnn is a plain entry's number only: a document given one, before or after the plain
    entry it names is made, has its entries read as that number with a suffix of their own."""
    tok = await _reg(client)
    manual = await _manual(client, tok, "2026-01-05", "opening stock")
    taken = (await _numbers(client, tok))[manual]
    assert _PLAIN.fullmatch(taken)
    upcoming = f"JE-{int(taken[3:]) + 1:05d}"
    inv, ref = await _finalized(client, tok, number=taken)
    ahead, ahead_ref = await _finalized(client, tok, number=upcoming)
    assert (ref, ahead_ref) == (taken, upcoming)
    later = await _manual(client, tok, "2026-01-06", "made after the document took its number")
    numbers = await _numbers(client, tok)
    assert numbers[manual] == taken and numbers[later] == upcoming
    by_doc = await _by_document(client, tok)
    for bill, number in ((inv, taken), (ahead, upcoming)):
        mine, = by_doc[bill]
        assert re.fullmatch(rf"{number}-[0-9A-F]{{4}}", mine), mine
    await _pay(client, tok, inv, 100.0)
    numbers = await _numbers(client, tok)
    assert f"{taken}-2" in numbers.values()
    await _same_everywhere(client, tok, numbers)
    r = await client.post(f"/accounting/journal-entries/{manual}/void", headers=_h(tok), json={"reason": "typo"})
    assert r.status_code == 200, r.text
    assert await _numbers(client, tok) == numbers
    await _same_everywhere(client, tok, numbers)


@pytest.mark.asyncio
async def test_documents_that_would_read_alike_each_keep_a_number_of_their_own(client):
    """The entry made first keeps the plain reading; a later one that would read the same (a
    document given a number another had, or one that looks like another's later entry or like
    the suffix a clash was given) takes a suffix, and no later posting changes either."""
    tok = await _reg(client)
    a, a_ref = await _finalized(client, tok, number="FIRST-1", total=50.0)
    await _rename(client, tok, a, "MOVED-1")
    # B takes the number A's first entry still reads as.
    b, b_ref = await _finalized(client, tok, number=a_ref)
    assert b_ref == a_ref
    # C is numbered like A's second entry would read, before A's second entry is made.
    c, c_ref = await _finalized(client, tok, number="MOVED-1-2")
    await _pay(client, tok, a, 50.0)
    numbers = await _numbers(client, tok)
    by_doc = await _by_document(client, tok)
    assert a_ref in by_doc[a] and by_doc[c] == ["MOVED-1-2"]
    clash_b, = by_doc[b]
    clash_a, = set(by_doc[a]) - {a_ref}
    assert re.fullmatch(rf"{re.escape(a_ref)}-[0-9A-F]{{4}}", clash_b), clash_b
    assert re.fullmatch(r"MOVED-1-2-[0-9A-F]{4}", clash_a), clash_a
    # D is numbered exactly like the suffixed number B's entry was given.
    d, d_ref = await _finalized(client, tok, number=clash_b)
    after = await _numbers(client, tok)
    assert {k: after[k] for k in numbers} == numbers
    given, = set(after.values()) - set(numbers.values())
    assert re.fullmatch(rf"{re.escape(clash_b)}-[0-9A-F]{{4}}", given), given
    await _same_everywhere(client, tok, after)
