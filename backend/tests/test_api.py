"""End-to-end tests for the FastAPI layer and the LangGraph HITL flow.

Docling and Gemini are replaced with fakes, so these run offline without API keys.
"""
import os
import subprocess
import sys
import uuid
from types import SimpleNamespace

# Must be set before main.py is imported: it creates the GenAI client at import time,
# and we never want tests to send traces to LangSmith.
os.environ.setdefault("GOOGLE_API_KEY", "test-key-not-called")
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGSMITH_TRACING"] = "false"
# Match production: server.py sets this too, but main.py is imported first below.
os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"

import pytest
from fastapi.testclient import TestClient

import main
import server
from schemas import InvoiceData, LineItem

PDF_BYTES = b"%PDF-1.4\n% fake invoice body\n"


def _invoice(vendor: str) -> InvoiceData:
    return InvoiceData(
        vendor_name=vendor,
        vendor_trn="100123456789012",
        invoice_number="INV-1001",
        subtotal=1000.00,
        tax_amount=50.00,
        total_amount=1050.00,
        line_items=[LineItem(description="Power", quantity=2, unit_price=500.00, total=1000.00)],
    )


class FakeConverter:
    def __init__(self):
        self.seen_paths = []

    def convert(self, path):
        self.seen_paths.append(path)
        doc = SimpleNamespace(export_to_markdown=lambda: "# TAX INVOICE")
        return SimpleNamespace(document=doc)


def _fake_client(parsed):
    async def generate_content(**_kwargs):
        usage = SimpleNamespace(prompt_token_count=1, candidates_token_count=1, total_token_count=2)
        return SimpleNamespace(parsed=parsed, usage_metadata=usage)

    return SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))


@pytest.fixture
def converter(monkeypatch):
    fake = FakeConverter()
    monkeypatch.setattr(main, "_get_converter", lambda: fake)
    return fake


@pytest.fixture
def api(monkeypatch, tmp_path, converter):
    """Yields a factory: api(parsed_invoice) -> TestClient backed by a throwaway SQLite DB."""
    monkeypatch.setattr(server, "DB_PATH", str(tmp_path / "checkpoints.sqlite"))
    clients = []

    def make(parsed):
        monkeypatch.setattr(main, "client", _fake_client(parsed))
        if not clients:
            clients.append(TestClient(server.app).__enter__())
        return clients[0]

    yield make
    for c in clients:
        c.__exit__(None, None, None)


def _upload(client, data=PDF_BYTES, name="invoice.pdf"):
    return client.post("/api/extract", files={"file": (name, data, "application/pdf")})


def test_compliant_invoice_completes(api, converter):
    res = _upload(api(_invoice("DEWA")))
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert body["needs_review"] is False
    assert "Successfully submitted to ERP" in body["routing_message"]
    # Temp upload is cleaned up after the run
    assert converter.seen_paths and not os.path.exists(converter.seen_paths[0])


def test_response_does_not_leak_internal_state(api):
    body = _upload(api(_invoice("DEWA"))).json()
    assert "markdown_content" not in body
    assert "file_path" not in body


def test_flagged_invoice_pauses_then_approve(api):
    client = api(_invoice("Apex Gulf Consulting"))
    body = _upload(client).json()
    assert body["status"] == "paused_for_review"
    assert body["next_step"] == ["human_review"]

    res = client.post(f"/api/review/{body['thread_id']}", json={"action": "approve", "reviewer_notes": "ok"})
    assert res.status_code == 200
    approved = res.json()
    assert approved["status"] == "approved_and_submitted"
    assert "Manual Override" in approved["routing_message"]
    assert "Successfully submitted to ERP" in approved["routing_message"]
    assert "markdown_content" not in approved

    # A second decision on the same thread is refused
    again = client.post(f"/api/review/{body['thread_id']}", json={"action": "approve"})
    assert again.status_code == 400


def test_flagged_invoice_reject(api):
    client = api(_invoice("Apex Gulf Consulting"))
    thread_id = _upload(client).json()["thread_id"]

    res = client.post(f"/api/review/{thread_id}", json={"action": "reject", "reviewer_notes": "fake vendor"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "rejected"
    assert "Rejected by AP Reviewer (fake vendor)" in body["routing_message"]
    assert "Successfully submitted" not in body["routing_message"]


def test_failed_extraction_routes_to_review(api):
    # Gemini returning no parsed object must not 500; it should fail safe to human review
    body = _upload(api(None)).json()
    assert body["status"] == "paused_for_review"
    assert body["routing_message"] == "Extraction failed."


def test_non_pdf_extension_rejected(api):
    res = _upload(api(_invoice("DEWA")), name="invoice.txt")
    assert res.status_code == 400


def test_pdf_extension_with_wrong_content_rejected(api):
    res = _upload(api(_invoice("DEWA")), data=b"MZ not really a pdf")
    assert res.status_code == 400
    assert res.json()["detail"] == "File is not a valid PDF."


def test_oversized_upload_rejected(api, monkeypatch):
    monkeypatch.setattr(server, "MAX_UPLOAD_BYTES", 10)
    res = _upload(api(_invoice("DEWA")))
    assert res.status_code == 413


def test_review_unknown_thread_404(api):
    client = api(_invoice("DEWA"))
    res = client.post(f"/api/review/{uuid.uuid4()}", json={"action": "approve"})
    assert res.status_code == 404


def test_review_malformed_thread_id_422(api):
    client = api(_invoice("DEWA"))
    res = client.post("/api/review/not-a-uuid", json={"action": "approve"})
    assert res.status_code == 422


@pytest.mark.parametrize(("needs_review", "expected"), [(True, "human_review"), (False, "erp_submission")])
def test_route_after_validation(needs_review, expected):
    assert main.route_after_validation({"needs_review": needs_review}) == expected


def test_server_enables_strict_msgpack():
    # Needs a fresh interpreter: LangGraph reads the variable only once, at import time
    env = {k: v for k, v in os.environ.items() if k != "LANGGRAPH_STRICT_MSGPACK"}
    code = (
        "import server; from langgraph.checkpoint.serde import _msgpack; "
        "assert _msgpack.STRICT_MSGPACK_ENABLED"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=os.path.dirname(server.__file__), env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
