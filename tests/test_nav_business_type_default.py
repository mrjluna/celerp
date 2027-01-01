# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""SAL-012: a company whose business type is not a jewelry trade starts with Consignment Out and
Consignment In hidden from its side menu, through the company's menu choices (ENH-003). The owner
shows them again in Settings > Navigation; a company that has made its own menu choices keeps
exactly those. The default is derived from the business type, and applies only to a company that
had no memo or consignment when it chose that type: choosing the type records that, so a company
from before the default, or one already using these documents, keeps both entries."""
from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from test_helpers import register_admin
import ui.app  # noqa: F401  (loads the modules, and with them the menu entries)
from ui.components.shell import visible_nav
from ui.nav_overrides import entry_id

from celerp.services.nav_overrides import DEFAULT_APPLIES

KEY = "nav_overrides"
MEMO_ENTRIES = {"memos", "consignment-in"}


def _new(vertical: str, **more) -> dict:
    """The settings of a company that chose ``vertical`` while it had no memo or consignment."""
    return {"vertical": vertical, DEFAULT_APPLIES: True, **more}


def _ids(settings: dict) -> set[str]:
    return {entry_id(i) for i in visible_nav(settings, "owner")}


@pytest.mark.parametrize("vertical", ["retail", "food_beverage", "saas", "blank"])
def test_a_non_jewelry_business_type_hides_memo_and_consignment(vertical):
    shown = _ids(_new(vertical))
    assert not shown & MEMO_ENTRIES
    # Only those two go: the same company with a choice of its own (a no-op order) shows the rest.
    assert shown == _ids(_new(vertical, **{KEY: {"entry_order": ["dashboard"]}})) - MEMO_ENTRIES


@pytest.mark.parametrize("vertical", ["gemstones", "watches", "coins_precious_metals"])
def test_a_jewelry_business_type_shows_memo_and_consignment(vertical):
    assert MEMO_ENTRIES <= _ids(_new(vertical))


@pytest.mark.parametrize("vertical", ["retail", "artwork"])
def test_a_company_from_before_the_default_keeps_memo_and_consignment(vertical):
    """A business type chosen before the default existed carries no record that it applies."""
    assert MEMO_ENTRIES <= _ids({"vertical": vertical})
    assert _ids({"vertical": vertical}) == _ids({})


def test_a_company_with_no_business_type_is_unchanged():
    assert MEMO_ENTRIES <= _ids({})
    assert _ids({}) == _ids(None)


def test_a_company_with_its_own_menu_choices_is_untouched():
    """Choices already saved are the company's menu: the business type default does not apply."""
    settings = _new("retail", **{KEY: {"hidden_groups": ["manufacturing"]}})
    assert MEMO_ENTRIES <= _ids(settings)


def test_the_default_never_shows_what_a_role_may_not_see():
    """The default only hides; a role without document access sees no memo entry either way."""
    from celerp.services.nav_overrides import business_type_default

    assert business_type_default(_new("retail")) == {"hidden_entries": sorted(MEMO_ENTRIES)}
    assert business_type_default(_new("gemstones")) == {}
    assert business_type_default({"vertical": "retail"}) == {}
    assert business_type_default({}) == {}


async def _choose(client, h: dict, vertical: str) -> None:
    r = await client.post("/companies/me/business-type", json={"vertical": vertical}, headers=h)
    assert r.status_code == 200, r.text


async def _company(client, session, h: dict):
    from celerp.models.company import Company

    company = await session.get(Company, uuid.UUID((await client.get("/companies/me", headers=h)).json()["id"]))
    await session.refresh(company)
    return company


@pytest.mark.asyncio
@pytest.mark.parametrize("doc_type", ["memo", "consignment_in"])
async def test_a_company_already_using_these_documents_keeps_both_entries(client, session, doc_type):
    """Choosing a business type does not hide the entries of a company that has such a document,
    and Reset does not hide them either."""
    h = {"Authorization": f"Bearer {await register_admin(client)}"}
    r = await client.post("/docs", headers=h, json={"doc_type": doc_type, "contact_id": "customer:1", "line_items": []})
    assert r.status_code == 200, r.text
    await _choose(client, h, "artwork")
    company = await _company(client, session, h)
    assert company.settings["vertical"] == "artwork"
    assert MEMO_ENTRIES <= _ids(company.settings)
    etag = (await client.get("/companies/me/nav-overrides", headers=h)).headers["ETag"]
    reset = await client.delete("/companies/me/nav-overrides", headers={**h, "If-Match": etag})
    assert reset.status_code == 200, reset.text
    assert MEMO_ENTRIES <= _ids((await _company(client, session, h)).settings)


@pytest.mark.asyncio
async def test_the_default_follows_each_change_of_business_type(client, session):
    """A company with no such document starts with them hidden; choosing the same type again
    changes nothing, and a type chosen once it has a memo shows them."""
    h = {"Authorization": f"Bearer {await register_admin(client)}"}
    await _choose(client, h, "retail")
    assert not _ids((await _company(client, session, h)).settings) & MEMO_ENTRIES
    r = await client.post("/docs", headers=h, json={"doc_type": "memo", "contact_id": "customer:1", "line_items": []})
    assert r.status_code == 200, r.text
    await _choose(client, h, "retail")
    assert not _ids((await _company(client, session, h)).settings) & MEMO_ENTRIES
    await _choose(client, h, "artwork")
    assert MEMO_ENTRIES <= _ids((await _company(client, session, h)).settings)


@pytest.mark.asyncio
async def test_the_owner_shows_them_again_in_settings_navigation(client, session):
    """Showing each hidden entry on the menu page keeps it shown, even once nothing else is hidden,
    and Reset goes back to the business type's default."""
    from celerp.main import app as api_app
    from celerp.models.company import Company
    from ui.app import app as ui_app

    tok = await register_admin(client)
    h = {"Authorization": f"Bearer {tok}"}
    assert (await client.post("/companies/me/business-type", json={"vertical": "retail"}, headers=h)).status_code == 200
    cid = (await client.get("/companies/me", headers=h)).json()["id"]

    def _bridged(t, timeout=10.0):
        return AsyncClient(transport=ASGITransport(app=api_app), base_url="http://test",
                           headers={"Authorization": f"Bearer {t}"}, follow_redirects=True)

    company = await session.get(Company, uuid.UUID(cid))
    with patch("ui.api_client._client", _bridged):
        async with AsyncClient(transport=ASGITransport(app=ui_app), base_url="http://ui",
                               follow_redirects=False, cookies={"celerp_token": tok}) as ui:
            page = (await ui.get("/settings/menu")).text
            assert 'data-entry="memos"' in page  # listed, so it can be shown again
            assert page.count("menu-editor__row--hidden") >= 2
            first = await ui.post("/settings/menu/hide", data={"kind": "entry", "id": "memos"})
            assert first.status_code == 200, first.text
            await session.refresh(company)
            assert _ids(company.settings) & MEMO_ENTRIES == {"memos"}
            second = await ui.post("/settings/menu/hide", data={"kind": "entry", "id": "consignment-in"})
            assert second.status_code == 200, second.text
            await session.refresh(company)
            assert MEMO_ENTRIES <= _ids(company.settings)
            assert KEY in company.settings  # the owner's choice is kept, not dropped as a reset

            reset = await ui.post("/settings/menu/reset")
            assert reset.status_code == 200, reset.text
    await session.refresh(company)
    assert KEY not in company.settings
    assert not _ids(company.settings) & MEMO_ENTRIES
