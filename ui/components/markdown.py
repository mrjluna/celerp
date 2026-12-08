# Copyright (c) 2026 Noah Severs
# SPDX-License-Identifier: LicenseRef-Proprietary
"""The Markdown an assistant reply uses, as FastHTML elements: paragraphs, headings, lists,
GFM tables, code, bold and italic. Every piece of the text becomes element text, so markup
written in a reply is shown as written and never becomes part of the page. Anything else,
links included, stays as typed."""

from __future__ import annotations

import re

from fasthtml.common import Br, Code, Div, Em, Li, Ol, P, Pre, Strong, Table, Tbody, Td, Th, Thead, Tr, Ul

_INLINE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*"
    r"|(?<![\w*])\*(?=[^\s*])(?P<italic>[^*\n]+?)(?<=[^\s*])\*(?![\w*])"
)
_HEADING = re.compile(r"\s{0,3}#{1,6}\s+(.*)")
_BULLET = re.compile(r"\s*[-*+]\s+(.*)")
_NUMBERED = re.compile(r"\s*(\d{1,9})[.)]\s+(.*)")
_RULE_CELL = re.compile(r":?-+:?")


def _inline(text: str) -> list:
    out: list = []
    end = 0
    for match in _INLINE.finditer(text):
        out.append(text[end:match.start()])
        if match["code"] is not None:
            out.append(Code(match["code"]))
        elif match["bold"] is not None:
            out.append(Strong(*_inline(match["bold"])))
        else:
            out.append(Em(*_inline(match["italic"])))
        end = match.end()
    out.append(text[end:])
    return [part for part in out if part != ""]


def _cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|")
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)]


def _is_table_start(lines: list[str], i: int) -> bool:
    if i + 1 >= len(lines) or "|" not in lines[i] or "|" not in lines[i + 1]:
        return False
    rule = _cells(lines[i + 1])
    return len(rule) == len(_cells(lines[i])) and all(_RULE_CELL.fullmatch(cell) for cell in rule)


def _table(lines: list[str], i: int) -> tuple[object, int]:
    head = _cells(lines[i])
    right = ["cell--right" if c.endswith(":") and not c.startswith(":") else None for c in _cells(lines[i + 1])]

    def row(cell, values: list[str]):
        values = (values + [""] * len(head))[:len(head)]
        return Tr(*[cell(*_inline(v), cls=cls) for v, cls in zip(values, right)])

    i += 2
    body = []
    while i < len(lines) and "|" in lines[i]:
        body.append(row(Td, _cells(lines[i])))
        i += 1
    return Div(Table(Thead(row(Th, head)), Tbody(*body)), cls="ai-md-table"), i


def render_markdown(text: str) -> Div:
    """``text`` as one block of elements."""
    lines = text.replace("\r\n", "\n").split("\n")
    blocks: list = []
    paragraph: list[str] = []

    def close_paragraph() -> None:
        if paragraph:
            parts: list = []
            for line in paragraph:
                parts += ([Br()] if parts else []) + _inline(line)
            blocks.append(P(*parts))
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("```"):
            close_paragraph()
            end = next((j for j in range(i + 1, len(lines)) if lines[j].lstrip().startswith("```")), len(lines))
            blocks.append(Pre(Code("\n".join(lines[i + 1:end]))))
            i = end + 1
        elif _is_table_start(lines, i):
            close_paragraph()
            table, i = _table(lines, i)
            blocks.append(table)
        elif heading := _HEADING.fullmatch(line):
            close_paragraph()
            blocks.append(P(*_inline(heading[1]), cls="ai-md-heading"))
            i += 1
        elif _BULLET.fullmatch(line) or _NUMBERED.fullmatch(line):
            close_paragraph()
            pattern = _BULLET if _BULLET.fullmatch(line) else _NUMBERED
            first = pattern.fullmatch(line)
            items = []
            while i < len(lines) and (item := pattern.fullmatch(lines[i])):
                items.append(Li(*_inline(item[item.lastindex])))
                i += 1
            # The list's first number as a number: the reply's text never reaches the attribute.
            blocks.append(Ul(*items) if pattern is _BULLET else Ol(*items, start=int(first[1])))
        else:
            if line.strip():
                paragraph.append(line)
            else:
                close_paragraph()
            i += 1
    close_paragraph()
    return Div(*blocks, cls="ai-md")
