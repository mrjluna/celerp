# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""Regression tests for relay-aware shell chrome."""
from __future__ import annotations

from fasthtml.common import to_xml

from ui.components.shell import (
    _STAR_CTA_JS,
    _relay_info_from_request,
    _topbar,
    relay_status_dot,
    star_supporter_card,
)
from ui.i18n import t


class _Request:
    def __init__(self, headers: dict[str, str]):
        self.headers = headers


def test_relay_request_uses_forwarded_customer_host_as_known_connection():
    info = _relay_info_from_request(_Request({
        "x-forwarded-host": "demo.celerp.com",
        "x-forwarded-proto": "https",
    }))
    assert info == {
        "connected": True,
        "public_url": "https://demo.celerp.com",
    }


def test_direct_request_keeps_relay_state_unknown():
    assert _relay_info_from_request(_Request({})) is None


def test_known_relay_topbar_does_not_reprobe_status():
    xml = to_xml(_topbar(
        [],
        user_email="admin@test.local",
        relay_info={
            "connected": True,
            "public_url": "https://demo.celerp.com",
        },
    ))
    assert 'hx-get="/topbar-relay-status"' not in xml
    assert "relay-dot--on" in xml
    assert 'href="https://demo.celerp.com"' in xml


def test_unknown_relay_topbar_probe_is_quiet():
    xml = to_xml(_topbar([], user_email="admin@test.local"))
    assert 'hx-get="/topbar-relay-status"' in xml
    assert 'data-quiet-error="1"' in xml
    # Nobody knows yet: the neutral dot, never the red of "not connected".
    assert 'class="relay-dot"' in xml
    assert "relay-dot--on" not in xml and "relay-dot--off" not in xml


def _dot_classes(xml: str) -> list[str]:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(xml, "html.parser")
    assert soup.select_one("#relay-dot-wrap") is not None
    (dot,) = soup.select("#relay-dot-wrap .relay-dot")
    return dot.get("class", [])


def test_the_relay_dot_tells_unknown_from_disconnected_from_connected():
    """Subject 12: one dot for the shell and the settings status answer. Unknown (not read yet, or
    the read failed) is neutral, a known disconnected state is off, a connection is on, and the
    tooltip says which of the known two it is."""
    unknown = to_xml(relay_status_dot({}))
    assert _dot_classes(unknown) == ["relay-dot"]
    assert "<a" not in unknown and t("msg.relay_not_connected") not in unknown

    off = to_xml(relay_status_dot({"connected": False}))
    assert _dot_classes(off) == ["relay-dot", "relay-dot--off"]
    assert t("msg.relay_not_connected") in off and 'href="/settings/cloud"' in off

    on = to_xml(relay_status_dot({"connected": True, "public_url": "https://demo.celerp.com"}))
    assert _dot_classes(on) == ["relay-dot", "relay-dot--on"]
    assert f"{t('msg.relay_connected')}: https://demo.celerp.com" in on and 'href="https://demo.celerp.com"' in on


def test_known_disconnected_topbar_is_off_and_does_not_reprobe():
    xml = to_xml(_topbar([], user_email="admin@test.local", relay_info={"connected": False}))
    assert 'hx-get="/topbar-relay-status"' not in xml
    assert _dot_classes(xml) == ["relay-dot", "relay-dot--off"]


async def test_the_status_answer_is_neutral_after_an_unsuccessful_read_and_off_when_disconnected(monkeypatch):
    """The settings status response uses the same dot: a failed or refused read leaves it neutral,
    and only a successful read of a disconnected relay turns it off."""
    import httpx
    from fasthtml.common import fast_app

    import ui.api_client as api
    from ui.routes import settings as settings_routes

    answers: dict = {}

    def local_client(token, **kwargs):
        def handler(request):
            if "error" in answers:
                raise httpx.ConnectError("down")
            return httpx.Response(answers["status"], json=answers.get("json", {}))
        return httpx.AsyncClient(base_url="http://api", transport=httpx.MockTransport(handler))

    monkeypatch.setattr(api, "_local_client", local_client)
    app, _rt = fast_app()
    settings_routes.setup_routes(app)

    async def dot() -> list[str]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://ui",
                                     cookies={"celerp_token": "tok"}) as c:
            r = await c.get("/topbar-relay-status")
        assert r.status_code == 200
        return _dot_classes(r.text)

    answers.update(status=500)
    assert await dot() == ["relay-dot"]
    answers.update(error=True)
    assert await dot() == ["relay-dot"]
    answers.pop("error")
    answers.update(status=200, json={"connected": False})
    assert await dot() == ["relay-dot", "relay-dot--off"]
    answers.update(json={"connected": True, "public_url": "https://demo.celerp.com"})
    assert await dot() == ["relay-dot", "relay-dot--on"]


def test_decorative_star_hydration_is_shared_and_serialized():
    assert "window.celerpStarFetch" in _STAR_CTA_JS
    assert "window.addEventListener('load'" in _STAR_CTA_JS
    card = to_xml(star_supporter_card())
    assert "celerpStarFetch('/stars/cta?medium=dashboard')" in card
    assert "celerpStarFetch('/stars/badge')" in card
    assert "fetch('/stars/badge')" not in card
