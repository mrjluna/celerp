# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""INV-005: Sold, Archived and Disposed are the Inventory page under their own menu entries, with
the same layout (cards, filters, table, footer). Each is titled as its menu entry. The inventory's
cards stay while one is open, and the view's own card is added last and selected."""
from __future__ import annotations

import pytest
from bs4 import BeautifulSoup
from fasthtml.common import to_xml

from ui.i18n import t
from ui.routes.inventory import _STATUS_LABEL_KEYS, _STATUS_VIEW_TITLES, _inventory_status_cards


def _active_card(soup):
    """The one selected card, which is not the only card: the others stay beside it."""
    cards = soup.select("a.status-card")
    active = [c for c in cards if c.get("aria-current") == "true"]
    assert len(active) == 1 and len(cards) > 1, "one card is selected beside the other cards"
    assert "status-card--active" in active[0].get("class", []) and active[0] is cards[-1]
    return active[0]


@pytest.mark.parametrize("status", ["sold", "archived", "disposed"])
def test_a_status_view_has_its_own_card_selected_beside_the_others(status):
    soup = BeautifulSoup(to_xml(_inventory_status_cards({"": 5, "available": 5}, status, listed=3)), "html.parser")
    card = _active_card(soup)
    assert card.select_one(".status-card-count").get_text(strip=True) == "3"
    assert f"status={status}" in card["href"]
    labels = [c.select_one(".status-card-label").get_text(strip=True) for c in soup.select("a.status-card")]
    assert labels[0] == t("inventory.all_but_past") and t("chip.available") in labels


def test_the_inventory_keeps_its_all_card():
    soup = BeautifulSoup(to_xml(_inventory_status_cards({"available": 5, "reserved": 1}, "")), "html.parser")
    labels = [c.get_text(strip=True) for c in soup.select("a.status-card .status-card-label")]
    assert labels[0] == t("inventory.all_but_past")


def test_each_status_view_is_titled_as_its_menu_entry():
    assert _STATUS_VIEW_TITLES == {"sold": "nav.sold_inventory", "archived": "nav.archived_inventory",
                                   "disposed": "nav.disposed_inventory"}


def _total_card(status: str, **kwargs):
    soup = BeautifulSoup(to_xml(_inventory_status_cards({"": 5, "available": 5}, status, currency="USD", listed=3,
                                                        **kwargs)), "html.parser")
    card = _active_card(soup)
    value = card.select_one(".status-card-total")
    return (card.select_one(".status-card-label").get_text(strip=True), card.select_one(".status-card-count").get_text(strip=True),
            value.get_text(" ", strip=True) if value and not value.get("aria-hidden") else None,
            soup.select_one(".status-cards").get("style"))


@pytest.mark.parametrize("status", ["archived", "disposed"])
def test_a_past_stock_view_has_its_card_valued_at_cost(status):
    """INV-036: Archived and Disposed show their own card alike: its count and, to a role that may
    see costs (the API sends card_costs only then), the value of the listed rows, labelled "at cost"
    (GEN-095). Without it the card shows its count alone."""
    label = t(_STATUS_LABEL_KEYS.get(status, "chip.total"))
    assert _total_card(status, card_costs={"": "40.00"}, listed_cost="12.50") == (
        label, "3", f"$12.50 {t('inventory.at_cost')}", _total_card("sold", card_costs={})[3])
    assert _total_card(status)[:3] == (label, "3", None)


def test_the_sold_card_shows_the_sale_price_never_the_cost():
    """Decision B: the Sold card carries the realized sale total with the note about sold items
    without a price. It is not a cost figure, so it has no "at cost" label, and a role without
    costs still sees it."""
    sold = t(_STATUS_LABEL_KEYS["sold"])
    for costs in ({"card_costs": {"": "40.00"}, "listed_cost": "40.00"}, {}):
        assert _total_card("sold", sold_total=150.0, **costs)[:3] == (sold, "3", "$150.00")
    noted = _total_card("sold", sold_total=150.0, sold_total_missing=2)
    assert noted[0] == f"{sold} ({t('inventory.sold_without_price', n=2)})" and noted[2] == "$150.00"
    assert _total_card("sold")[:3] == (sold, "3", None)


def test_the_other_cards_carry_their_own_cost_at_cost_beside_the_sold_card():
    soup = BeautifulSoup(to_xml(_inventory_status_cards({"": 5, "available": 5}, "sold", currency="USD", listed=3,
                                                        sold_total=150.0, card_costs={"": "40.00", "available": "40.00"},
                                                        listed_cost="12.50")), "html.parser")
    every = soup.select("a.status-card")[0]
    assert every.select_one(".status-card-total").get_text(" ", strip=True) == f"$40.00 {t('inventory.at_cost')}"
    assert t("inventory.at_cost") not in _active_card(soup).get_text()


@pytest.mark.parametrize("status", ["sold", "archived", "disposed"])
def test_each_status_view_labels_its_search_alike(status):
    """INV-036: every view's search reads "Search <view> inventory" (inventory.search_<view>);
    a view whose label no catalog has yet reads "Search inventory", never the key."""
    from ui.routes.inventory import _STATUS_SEARCH_LABELS, _search_label
    key = f"inventory.search_{status}"
    assert _STATUS_SEARCH_LABELS[status] == key
    expected = t(key) if t(key) != key else t("inventory.search_any")
    assert _search_label(status) == expected


async def test_a_role_without_costs_sees_no_cost_on_the_sold_view(client, session):
    """INV-036: /items/valuation?status=sold sends card_costs and cost_total only to a role holding
    view_inventory_costs, so a manager without it sees counts alone on every cost card."""
    from test_helpers import grant_permission, perm_setup, sell_item
    ctx = await perm_setup(client, session, currency="USD")
    await grant_permission(client, ctx["admin_h"], "view_inventory_costs", "admin")
    await sell_item(client, ctx["admin_h"], ctx["item_id"])

    def sold(headers):
        return client.get("/items/valuation", params={"status": "sold"}, headers=headers)

    owner, manager = (await sold(ctx["admin_h"])).json(), (await sold(ctx["manager_h"])).json()
    assert owner["count_by_status"].get("sold") == manager["count_by_status"].get("sold") == 1
    assert owner["card_counts"].get("sold") == manager["card_counts"].get("sold") == 1
    assert "sold" in owner["card_costs"]
    assert "card_costs" not in manager and "cost_total" not in manager
    soup = BeautifulSoup(to_xml(_inventory_status_cards(
        manager["card_counts"], "sold", currency="USD", listed=manager["total_scoped_count"],
        card_costs=manager.get("card_costs"), listed_cost=manager.get("cost_total"))), "html.parser")
    card = _active_card(soup)
    assert card.select_one(".status-card-count").get_text(strip=True) == "1"
    assert not soup.select(".status-card-total")
