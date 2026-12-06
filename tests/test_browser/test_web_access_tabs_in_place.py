# Copyright (c) 2026 Noah Severs. All rights reserved.
# SPDX-License-Identifier: LicenseRef-Proprietary
"""GEN-046: the Web Access tabs swap their panel in place, push the tab into the address, and
the page is not reloaded."""
import pytest

pytestmark = pytest.mark.browser


def test_tabs_swap_without_reloading_the_page(page, ui_server, monkeypatch):
    import celerp.gateway.state as gw_state
    import ui.routes.settings_cloud as sc

    async def _fake_relay_state(token):
        return ("connecting", "https://demo.celerp.com", "team", False, True, True, True)

    monkeypatch.setattr(sc, "_relay_state", _fake_relay_state)
    monkeypatch.setattr(gw_state, "get_commercial_mode", lambda: "celerp_direct")

    page.goto(f"{ui_server}/settings/cloud", wait_until="domcontentloaded")
    page.wait_for_selector(".settings-tabs a.tab")
    page.evaluate("window.__same_document = true")
    for key in ("website", "accounting", "payments", "status"):
        href = "/settings/payments" if key == "payments" else "/settings/cloud" + ("" if key == "status" else f"?tab={key}")
        link = page.locator(f'.settings-tabs a.tab[href="{href}"]') if key != "status" else page.locator(".settings-tabs a.tab").first
        link.click()
        page.wait_for_function("(k) => document.querySelector('.settings-tabs a.tab--active') && "
                               "document.querySelector('.settings-tabs a.tab--active').getAttribute('href').includes(k === 'status' ? 'cloud' : k)", arg=key)
        assert page.evaluate("window.__same_document") is True, f"{key} tab reloaded the page"
        assert page.locator("#cloud-tabbed .settings-tabs").count() == 1
        if key != "status":
            assert key in page.url or key == "payments" and "payments" in page.url
    assert page.locator(".settings-tabs a.tab--active").count() == 1
