# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: MIT
"""Which inventory columns a company opens with.

A company made before the compact column set keeps the columns it had: weight, pieces, barcode,
purchase unit and every price list, with the cost total. A new company opens with the compact
set. Either way a saved choice wins: the company's own item schema, then the user's column setup.
"""
from __future__ import annotations

import pytest

from celerp.services.field_schema import COMPACT_ITEM_COLUMNS, _BASE_FIELDS, effective_field_schema
from celerp.services.provisioning import provision_additional_company, provision_migration_company
from ui.routes.inventory import _resolve_visible_cols

OLDER_DEFAULTS = {"weight", "pieces", "barcode", "purchase_unit"}
PRICE_LISTS = [{"name": "Retail"}, {"name": "Wholesale"}, {"name": "Cost"}]
PRICES = {"retail_price", "wholesale_price", "cost_price", "cost_price_total"}


def _shown(settings: dict, col_prefs: dict | None = None) -> set[str]:
    return set(_resolve_visible_cols(effective_field_schema(settings), col_prefs or {}, []))


def test_an_existing_company_without_saved_columns_keeps_the_columns_it_had():
    shown = _shown({"price_lists": PRICE_LISTS})
    assert OLDER_DEFAULTS <= shown, OLDER_DEFAULTS - shown
    assert PRICES <= shown, PRICES - shown


def test_a_new_company_opens_with_the_compact_columns():
    shown = _shown({"price_lists": PRICE_LISTS, COMPACT_ITEM_COLUMNS: True})
    assert not OLDER_DEFAULTS & shown
    # The main sell price only; the other price lists and the cost total are in Columns.
    assert PRICES & shown == {"retail_price"}


@pytest.mark.parametrize("compact", [False, True])
def test_the_company_s_saved_item_schema_is_honoured(compact):
    stored = [{**f, "show_in_table": f["key"] in {"sku", "barcode"}} for f in _BASE_FIELDS]
    settings = {"price_lists": PRICE_LISTS, "item_schema": stored, **({COMPACT_ITEM_COLUMNS: True} if compact else {})}
    shown = _shown(settings)
    assert {"sku", "barcode"} <= shown
    assert not {"weight", "pieces", "purchase_unit", "name"} & shown


@pytest.mark.parametrize("compact", [False, True])
def test_the_user_s_saved_column_setup_is_honoured(compact):
    settings = {"price_lists": PRICE_LISTS, **({COMPACT_ITEM_COLUMNS: True} if compact else {})}
    prefs = {"inventory": {"vis": {"barcode": False, "weight": True, "wholesale_price": False, "pieces": True}}}
    shown = _shown(settings, prefs)
    assert {"weight", "pieces"} <= shown
    assert not {"barcode", "wholesale_price"} & shown


@pytest.mark.asyncio
async def test_a_company_made_now_is_marked_as_new_and_a_restored_one_is_not(client, session):
    from sqlalchemy import select
    from celerp.models.company import Company, User
    from celerp.services.provisioning import provision_restored_company
    import uuid

    r = await client.post("/auth/register", json={
        "company_name": "Compact Co", "email": "cols@celerp.test", "name": "Owner", "password": "pw12345a"})
    assert r.status_code in (200, 201), r.text
    owner = (await session.execute(select(User).where(User.email == "cols@celerp.test"))).scalar_one()
    first = (await session.execute(select(Company).where(Company.name == "Compact Co"))).scalar_one()
    second = await provision_additional_company(session, user=owner, company_name="Second Co")
    staged = await provision_migration_company(session, owner=owner, company_name="Staged Co")
    for company in (first, second, staged):
        assert company.settings.get(COMPACT_ITEM_COLUMNS) is True, company.name
    # A backup restores the company as it was: one made before keeps the columns it had.
    restored = await provision_restored_company(
        session, owner=owner, company_name="Restored Co", company_id=uuid.uuid4(), settings={"currency": "USD"})
    assert COMPACT_ITEM_COLUMNS not in restored.settings

    schema = (await client.get("/companies/me/item-schema",
                               headers={"Authorization": f"Bearer {r.json()['access_token']}"})).json()
    by_key = {f["key"]: f for f in schema}
    assert not any(by_key[k]["show_in_table"] for k in OLDER_DEFAULTS)
