"""Shared record sections, using the document card's header and body styles."""
from fasthtml.common import A, Button, Details, Div, H3, P, Span, Summary
from ui.components.icons import icon


def cell_edit_actions(*buttons):
    """The Save / Cancel buttons of a table cell being edited. They float under the field instead
    of sitting in the cell, so opening a dropdown or an editor never makes the row taller and
    pushes the fields below it down."""
    return Span(*buttons, cls='cell-edit-actions')


def section_header(title, *, icon_name=None, extra=None, collapsible=False, summary=None):
    """A card's header. A collapsible one is the card's <summary>, so the whole row opens and
    closes it by mouse or keyboard; its one-line muted summary says what is inside while closed."""
    tag = Summary if collapsible else Div
    return tag(
        Span(icon(icon_name), cls='section-icon') if icon_name else None,
        H3(title, cls='section-title'),
        Span(summary, cls='section-summary') if summary not in (None, '') else None,
        extra,
        Span(icon('chevron-down'), cls='section-chevron') if collapsible else None,
        cls='section-header',
    )


def section_card(title, *children, icon_name=None, collapsible=False, header_extra=None,
                 body_cls=None, cls='', summary=None, open=False, **attrs):
    tag = Details if collapsible else Div
    body = (Div(*children, cls=body_cls),) if body_cls else children
    if collapsible and open:
        attrs['open'] = True
    return tag(section_header(title, icon_name=icon_name, extra=header_extra, collapsible=collapsible,
                              summary=summary),
               *body, cls=f'doc-section {cls}'.strip(), **attrs)


def empty_section(text, add_label=None, add_href=None):
    """An empty section: a dashed box with one sentence, and an add link only when the caller
    passes one (it passes one only when the user may add)."""
    return Div(P(text, cls='empty-section-text'),
               A(add_label, href=add_href, cls='empty-section-add') if add_label and add_href else None,
               cls='empty-section')


def detail_views(panes, *, label):
    """A record's sections as tabs (GEN-065), built once for every detail page.

    ``panes`` is a list of (key, title, count, children); a pane whose children are all empty
    is left out, so a tab that does not apply never shows. Every pane stays in the page: a
    hidden one keeps its unsaved input, and its lazy parts load as before. The first pane is
    the default; the browser remembers the reader's tab for the page (celerp-page.js).
    A count of None shows no pill; a lazy pane fills its pill from the [data-pane-count] its
    content carries once loaded."""
    panes = [(k, title, count, kids) for k, title, count, kids in panes if any(kids)]
    tabs = [Button(title, Span('' if count is None else str(count), cls='tab-count',
                               hidden=count is None and None),
                   type='button', role='tab', id=f'dv-tab-{k}', aria_controls=f'dv-pane-{k}',
                   aria_selected='true' if i == 0 else 'false', tabindex='0' if i == 0 else '-1',
                   data_pane=k, cls='detail-tab')
            for i, (k, title, count, kids) in enumerate(panes)]
    return Div(
        Div(*tabs, role='tablist', aria_label=label, cls='detail-tabs'),
        *[Div(*kids, id=f'dv-pane-{k}', role='tabpanel', aria_labelledby=f'dv-tab-{k}', data_pane=k,
              cls='detail-pane', hidden=i > 0 or None)
          for i, (k, title, count, kids) in enumerate(panes)],
        cls='detail-views', data_detail_views='1',
    )
