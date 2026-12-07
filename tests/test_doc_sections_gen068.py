# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""GEN-068: a document's History reads without noise (no-change updates and repeated rows left
out, never removed from the ledger) and counts what it shows; Terms & notes and Internal name
who sees them."""
from __future__ import annotations

from ui.components.activity import quiet_history
from ui.components.table import EMPTY


def _row(event_type="doc.updated", field_key="", old=EMPTY, new=EMPTY, who="Ann", event="Updated", rid=1):
    return {"id": rid, "event_type": event_type, "who": who, "event": event, "field_key": field_key,
            "old": old, "new": new, "first": True}


def test_an_update_that_changed_no_field_is_left_out():
    assert quiet_history([_row()]) == []


def test_an_update_that_changed_a_field_stays():
    row = _row(field_key="reference", old="A", new="B")
    assert quiet_history([row]) == [row]


def test_a_lifecycle_event_without_a_field_stays():
    row = _row(event_type="doc.finalized", event="Finalized")
    assert quiet_history([row]) == [row]


def test_a_repeated_row_is_left_out_but_not_a_different_one():
    a = _row(field_key="reference", old="A", new="B", rid=1)
    again = _row(field_key="reference", old="A", new="B", rid=2)
    other = _row(field_key="reference", old="B", new="C", rid=3)
    assert quiet_history([a, again, other]) == [a, other]


def test_the_input_is_not_changed():
    rows = [_row(), _row(field_key="x", old="1", new="2")]
    quiet_history(rows)
    assert len(rows) == 2
