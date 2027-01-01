# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: BUSL-1.1
"""Review item 19: a completed write-off's cost in the lists index is what the write-off took out
of stock and posted, to the cent, never its quantity times a unit cost worked out again. Undone,
it reads as an open write-off does; a role that may not see costs never receives it."""
from __future__ import annotations

from decimal import Decimal

import pytest

from celerp.models.projections import Projection
from test_posting_roles_kept_stock import _available, _ok, _write_off
from test_stock_list_index_api import _row

pytestmark = pytest.mark.asyncio


async def _posted(session, auth, wo: str, cycle: int = 0) -> str:
    """What the write-off's entry of run ``cycle`` debited."""
    session.expire_all()
    je = (await session.get(Projection, {"company_id": auth["company_id"],
                                         "entity_id": f"je:auto:{wo}:writeoff:{cycle}"})).state
    return f"{sum(Decimal(str(e['debit'] or 0)) for e in je['entries']):.2f}"


@pytest.mark.parametrize("cost, qty, out", [(10.0, 3, 1), (10.0, 3, 2), (10.02, 4, 2), (20.0, 7, 3), (0.05, 3, 1)])
async def test_a_completed_write_off_lists_the_cost_it_posted(session, client, auth, cost, qty, out):
    lot = await _available(client, auth, cost, qty)
    wo = await _write_off(client, auth, lot, out)
    assert (await _row(client, auth["headers"], wo))["cost_value"] == await _posted(session, auth, wo)


async def test_two_lines_list_the_sum_posted_and_a_second_run_lists_its_own_posting(session, client, auth):
    from test_company_settings_owners import _user_with_role

    first, second = await _available(client, auth, 10.0, 3), await _available(client, auth, 20.0, 7)
    wo = (await _ok(client, auth, "POST", "/lists/writeoff", {"entity_ids": [first, second]}))["id"]
    for lot, out in ((first, 1), (second, 3)):
        await _ok(client, auth, "POST", f"/lists/{wo}/writeoff-line", {"item_id": lot, "qty_out": out, "account": "6950"})
    await _ok(client, auth, "POST", f"/lists/{wo}/write-off")
    assert (await _row(client, auth["headers"], wo))["cost_value"] == await _posted(session, auth, wo)

    operator = await _user_with_role(client, session, auth["headers"], "operator")
    assert "cost_value" not in await _row(client, operator, wo)

    # Undone, it is an open write-off again, valued as one; run again, it gives that run's posting alone.
    await _ok(client, auth, "POST", f"/lists/{wo}/undo-write-off")
    assert (await _row(client, auth["headers"], wo))["cost_value"] is not None
    await _ok(client, auth, "POST", f"/lists/{wo}/write-off")
    assert (await _row(client, auth["headers"], wo))["cost_value"] == await _posted(session, auth, wo, 1)
