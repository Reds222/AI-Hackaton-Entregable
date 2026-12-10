import base64
import json

import httpx
import pytest
from typer.testing import CliRunner

from paper_audit.cli import app
from paper_audit.gemini import GeminiProvider
from paper_audit.provider import Extraction, VisionAssessment
from paper_audit.settings import Settings


@pytest.fixture
def gemini_settings(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("PAPER_AUDIT_MODEL_FAST", "gemini-2.5-flash-lite")
    monkeypatch.delenv("PAPER_AUDIT_MODEL_REASONING", raising=False)
    monkeypatch.delenv("PAPER_AUDIT_MODEL_VISION", raising=False)
    return Settings(mode="gemini", max_model_calls=1)


def test_review_rejects_missing_gemini_key_before_creating_output(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("PAPER_AUDIT_MODEL_FAST", "gemini-2.5-flash-lite")
    output = tmp_path / "not-created"
    result = CliRunner().invoke(
        app,
        ["review", "--mode", "gemini", "--input", str(tmp_path), "--output", str(output)],
    )
    assert result.exit_code == 1
    assert "Gemini mode requires GEMINI_API_KEY" in result.output
    assert not output.exists()


def test_invalid_gemini_role_model_fails_without_request(tmp_path, gemini_settings, monkeypatch):
    monkeypatch.setenv("PAPER_AUDIT_MODEL_REASONING", "openai-model")
    with pytest.raises(ValueError, match="requires Gemini model IDs"):
        GeminiProvider(gemini_settings, tmp_path)


@pytest.mark.parametrize(
    ("status", "body", "error", "record_status"),
    [
        (429, {"error": {"message": "test-gemini-key"}}, "HTTP 429", "error"),
        (200, {"promptFeedback": {"blockReason": "SAFETY"}}, "refused", "incomplete_or_refused"),
        (
            200,
            {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "{}"}]}}]},
            "invalid_output",
            "invalid_output",
        ),
    ],
)
def test_gemini_error_uses_budget_and_omits_response_body(
    tmp_path, gemini_settings, status, body, error, record_status
):
    client = GeminiProvider(
        gemini_settings,
        tmp_path,
        transport=httpx.MockTransport(lambda _: httpx.Response(status, json=body)),
    )
    with pytest.raises(ValueError, match="budget exhausted"):
        client.ask("claims", [], Extraction, reserve=1)
    assert client.calls == []
    with pytest.raises(ValueError, match=error) as failure:
        client.ask("claims", [], Extraction)
    assert "test-gemini-key" not in str(failure.value)
    assert client.remaining == 0
    assert len(client.calls) == 1
    trace = (tmp_path / "provider/call-001.json").read_text()
    assert "test-gemini-key" not in trace
    assert json.loads(trace)["record"]["status"] == record_status
    assert json.loads(trace)["response"] is None


def test_gemini_vision_sends_image_but_only_traces_its_hash(tmp_path, gemini_settings, monkeypatch):
    monkeypatch.setenv("PAPER_AUDIT_MODEL_VISION", "gemini-2.5-flash-lite")
    image = b"synthetic image fixture"

    def respond(request):
        parts = json.loads(request.content)["contents"][0]["parts"]
        assert parts[1]["inlineData"]["mimeType"] == "image/png"
        assert base64.b64decode(parts[1]["inlineData"]["data"]) == image
        assessment = VisionAssessment(evidence_id="page-1", legible=True, observation="Fixture")
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"thought": True, "text": "synthetic internal text"},
                                {"text": assessment.model_dump_json()},
                            ]
                        },
                    }
                ]
            },
        )

    provider = GeminiProvider(gemini_settings, tmp_path, transport=httpx.MockTransport(respond))
    assert provider.ask("vision", {"page": 1}, VisionAssessment, role="vision", image=image).legible
    trace = (tmp_path / "provider/call-001.json").read_text()
    assert len(json.loads(trace)["request"]["image_sha256"]) == 64
    assert base64.b64encode(image).decode() not in trace
    assert "synthetic internal text" not in trace
