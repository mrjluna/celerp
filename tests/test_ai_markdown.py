# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary

"""An assistant reply is rendered from its Markdown, and markup written in it stays text."""

from __future__ import annotations

from fasthtml.common import to_xml

from celerp_ai.ui_routes import _msg_bubble

_REPLY = """**Top items** for *March*:

| Item | Qty |
|------|----:|
| <script>alert(1)</script> | **3** |
| a \\| b | 2 |

- first
- `x < y`"""


def test_a_reply_renders_tables_bold_and_lists_and_escapes_markup():
    html = to_xml(_msg_bubble("ai", _REPLY))
    assert "<table>" in html and "<th>Item</th>" in html
    assert "<strong>Top items</strong>" in html and "<strong>3</strong>" in html
    assert "<em>March</em>" in html and "<li>first</li>" in html
    assert "<code>x &lt; y</code>" in html and "a | b" in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "**" not in html and "|---" not in html


def test_the_readers_own_words_and_errors_show_as_typed():
    for html in (to_xml(_msg_bubble("user", "**not bold**")),
                 to_xml(_msg_bubble("ai", "**not bold**", error=True))):
        assert "**not bold**" in html and "<strong>" not in html


def test_arithmetic_and_names_with_stars_or_underscores_are_left_alone():
    html = to_xml(_msg_bubble("ai", "2 * 3 * 4 and unit_price_total"))
    assert "<em>" not in html and "2 * 3 * 4 and unit_price_total" in html


def test_a_numbered_list_starts_at_its_first_number():
    html = to_xml(_msg_bubble("ai", "3. third\n4. fourth"))
    assert '<ol start="3">' in html and "<li>third</li>" in html
    # The number is read as a number, so leading zeros fall away.
    assert '<ol start="7">' in to_xml(_msg_bubble("ai", "007) seventh"))
