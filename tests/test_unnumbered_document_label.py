# A document with no number is named by a readable label, never by its internal id (GEN-036).
from __future__ import annotations

from fasthtml.common import to_xml

from ui.i18n import t


def test_contact_documents_tab_labels_an_unnumbered_document():
    from ui.routes.contacts import _documents_tab
    draft = {"entity_id": "doc:11111111-2222-3333-4444-555555555555", "doc_type": "invoice", "status": "draft",
             "issue_date": "2026-10-12", "total_amount": 5.0}
    html = to_xml(_documents_tab([draft], show_files=False))
    assert t("doc.unnumbered") in html
    assert 'href="/docs/doc:11111111-2222-3333-4444-555555555555"' in html  # the link still opens the draft
    assert ">doc:11111111" not in html


def test_subscription_summary_names_a_document_without_a_reference_readably():
    from celerp_subscriptions.summary import _ref
    assert _ref({"ref_id": "INV-7"}, "doc:abc") == "INV-7"
    assert _ref({}, "doc:abc") == t("doc.unnumbered")
    assert _ref(None, "doc:abc") == t("doc.unnumbered")
    assert _ref(None, None) is None
