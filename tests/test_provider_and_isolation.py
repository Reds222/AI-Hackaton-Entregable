import os
from pathlib import Path

import pytest

from paper_audit.acquisition import public_target
from paper_audit.contracts import Scope
from paper_audit.inputs import inventory
from paper_audit.provider import Candidate, Extraction, extract
from paper_audit.readers import ReadContext, ingest
from paper_audit.sandbox import docker_info, execute_code
from paper_audit.settings import Settings
from paper_audit.pipeline import code_plans


def test_fake_provider_cannot_create_anchors(tmp_path):
    path = tmp_path / "paper.md"
    path.write_text("## Results\nWe found the synthetic association after calibration.\n")
    settings = Settings()
    manifest = inventory(tmp_path, tmp_path, "paper.md", [], settings)
    sources, _ = ingest(ReadContext(tmp_path, manifest, settings, None))
    truth = sources[1]

    class FakeProvider:
        remaining = 1

        def ask(self, *_args):
            base = dict(
                importance="central",
                population="unsupported",
                outcome=None,
                comparison=None,
                unit=None,
                conditions=None,
            )
            return Extraction(
                claims=[
                    Candidate(evidence_id="invented", quote=truth.content, **base),
                    Candidate(evidence_id=truth.evidence_id, quote="invented quote", **base),
                    Candidate(evidence_id=truth.evidence_id, quote=truth.content, **base),
                ]
            )

    claims, issues = extract(FakeProvider(), [(truth, "results")], 2000)
    assert len(claims) == 1 and claims[0].population is None
    assert len(issues) == 2


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/data.csv",
        "https://[::1]/data.csv",
        "https://169.254.169.254/data.csv",
        "https://user:secret@example.org/data.csv",
        "https://example.org/correction.pdf",
    ],
)
def test_public_resource_policy(url):
    with pytest.raises(ValueError):
        public_target(url)


@pytest.fixture
def docker_image():
    image = os.getenv("PAPER_AUDIT_TEST_DOCKER_IMAGE")
    if not image or not docker_info():
        pytest.skip("Set PAPER_AUDIT_TEST_DOCKER_IMAGE to a locally installed Python Docker image")
    return image


def isolated(tmp_path: Path, image: str, script: str, seconds=8):
    (tmp_path / "paper.md").write_text("Reproduction entry point: run.py; inputs: data.csv\n")
    (tmp_path / "data.csv").write_text("id,x\na,2\n")
    (tmp_path / "run.py").write_text(script)
    settings = Settings(execute_code=True, docker_image=image, sandbox_seconds=seconds)
    manifest = inventory(tmp_path, tmp_path, "paper.md", [], settings)
    sources, _ = ingest(ReadContext(tmp_path, manifest, settings, None))
    plans = []
    code_plans(plans, manifest, sources)
    assert len(plans) == 1 and plans[0].scope == Scope.CODE
    return execute_code(settings, tmp_path, manifest, plans[0])


def test_real_sandbox_denies_network_and_secrets(tmp_path, docker_image, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-not-a-key")
    result = isolated(
        tmp_path,
        docker_image,
        """
import os
import socket
import errno
assert os.getuid() != 0
assert "OPENAI_API_KEY" not in os.environ
assert socket.if_nameindex() == [(1, "lo")]
try:
    open("/input/data.csv", "w")
except OSError as failure:
    assert failure.errno in (errno.EROFS, errno.EACCES)
else:
    raise AssertionError("read-only input mount")
with open("/output/proof.txt", "w") as handle:
    handle.write("synthetic proof")
print("isolation checks passed")
""",
    )
    assert result.state == "executed", result.model_dump()
    assert "isolation checks passed" in result.details["stdout_stderr"]


def test_real_sandbox_kills_over_budget_script(tmp_path, docker_image):
    result = isolated(tmp_path, docker_image, "import time\ntime.sleep(30)\n", seconds=3)
    assert result.state == "error"
    assert "wall-time" in result.reason


def test_docker_absence_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr("paper_audit.sandbox.docker_settings", lambda: (None, None))
    result = isolated(tmp_path, "synthetic-image", "print('should not execute')\n")
    assert result.state == "blocked"
    assert result.exit_code is None


def test_r_protocol_decodes_typed_documented_columns():
    from paper_audit.r_adapter import decode_rows

    output = "OBJECT\t636f7265\t2\tsn\t6964,7769647468\nROW\t61,382e35\nROW\t62,-\n"
    frame = decode_rows(output)["core"]
    assert frame.loc[0, "id"] == "a"
    assert frame.loc[0, "width"] == 8.5
    assert frame["width"].isna().sum() == 1


def test_real_r_fallback_for_list(tmp_path):
    import subprocess

    from paper_audit.r_adapter import decode

    image = os.getenv("PAPER_AUDIT_TEST_R_IMAGE")
    if not image or not docker_info():
        pytest.skip("Set PAPER_AUDIT_TEST_R_IMAGE to a locally installed R Docker image")
    path = tmp_path / "nested.rds"
    with path.open("wb") as file:
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--pull",
                "never",
                image,
                "Rscript",
                "--vanilla",
                "-e",
                'saveRDS(list(core=matrix(c(8, 12, 4, 16), ncol=2, dimnames=list(NULL,c("a","b")))), file("/dev/stdout","wb"))',
            ],
            stdout=file,
            stderr=subprocess.PIPE,
            check=True,
            timeout=30,
        )
    settings = Settings(r_image=image)
    manifest = inventory(tmp_path, tmp_path, None, [], settings)
    frames, returned_image = decode(path, ReadContext(tmp_path, manifest, settings, None))
    assert returned_image.startswith("sha256:")
    assert list(frames["(unnamed)$core"]["a"]) == [8.0, 12.0]


def test_model_plan_checks_population_and_explicit_file(tmp_path):
    from paper_audit.planning import make_claim, model_plan
    from paper_audit.provider import Binding

    (tmp_path / "paper.md").write_text(
        "## Methods\n"
        "The mean of depth for ridge sites was calculated from field.csv with 3 raw rows, "
        "one independent row per site, all rows, no missing values. Depth is measured in cm.\n"
        "## Results\n"
        "For ridge sites, the mean of depth was 12.5 cm.\n"
    )
    (tmp_path / "field.csv").write_text("site,depth\na,11\nb,12.5\nc,14\n")
    settings = Settings()
    manifest = inventory(tmp_path, tmp_path, "paper.md", [], settings)
    sources, tables = ingest(ReadContext(tmp_path, manifest, settings, None))
    lookup = {source.evidence_id: source for source in sources}
    methods = next(e for e in sources if e.content.startswith("The mean of depth"))
    result = next(e for e in sources if e.content.startswith("For ridge sites"))
    claim = make_claim(manifest, result, result.content)
    base = Binding(
        claim_id=claim.claim_id,
        method_id=methods.evidence_id,
        method_quote=methods.content,
        table_id=next(iter(tables)),
        method="mean",
        published="12.5",
        population="ridge sites",
        unit="cm",
        field="depth",
        other=None,
        comparison=None,
        identifier="site",
        rows=3,
    )
    plan = model_plan(claim, base, lookup, tables, {methods.evidence_id})
    assert plan.scope == Scope.REPRODUCTION and not plan.missing
    wrong_group = base.model_copy(update={"population": "valley sites"})
    bad_plan = model_plan(claim, wrong_group, lookup, tables, {methods.evidence_id})
    assert bad_plan.abstention.value == "scientific_ambiguity"
    assert any("population" in reason for reason in bad_plan.missing)
    assert "check" in plan.plan_id


def test_openai_sdk_roundtrip_without_network(tmp_path, review, monkeypatch):
    import json

    import httpx
    import openai

    paper = tmp_path / "article"
    paper.mkdir()
    quote = "We observed 7 of 20 gauges (35%) reporting."
    (paper / "paper.md").write_text(f"## Results\n{quote}\n")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("PAPER_AUDIT_MODEL_FAST", "fixture-model")
    monkeypatch.delenv("PAPER_AUDIT_MODEL_VISION", raising=False)
    original = openai.OpenAI
    calls = []

    def respond(request):
        assert request.url == "https://api.openai.com/v1/responses"
        body = json.loads(request.content)
        assert body["store"] is False
        assert body["text"]["format"]["strict"] is True
        schema = body["text"]["format"]["name"]
        calls.append(schema)
        payload = json.loads(body["input"])
        if schema == "Extraction":
            source = next(item for item in payload if item["text"] == quote)
            answer = Extraction(
                claims=[
                    Candidate(
                        evidence_id=source["evidence_id"],
                        quote=quote,
                        importance="supporting",
                        population=None,
                        outcome=None,
                        comparison=None,
                        unit=None,
                        conditions=None,
                    )
                ]
            )
        else:
            assert schema == "ContextAssessment"
            from paper_audit.provider import ContextAssessment

            answer = ContextAssessment(
                evidence_id=payload["evidence_id"],
                quote=quote,
                comparable=True,
                reason="Fixture accepts the documented quantities and comparison.",
            )
        return httpx.Response(
            200,
            json={
                "id": f"resp_fixture_{len(calls)}",
                "object": "response",
                "created_at": 1,
                "status": "completed",
                "model": "fixture-model",
                "output": [
                    {
                        "id": "msg_fixture",
                        "type": "message",
                        "status": "completed",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": answer.model_dump_json(),
                                "annotations": [],
                            }
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 7,
                    "output_tokens": 3,
                    "total_tokens": 10,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
            },
        )

    def test_client(**kwargs):
        return original(http_client=httpx.Client(transport=httpx.MockTransport(respond)), **kwargs)

    monkeypatch.setattr(openai, "OpenAI", test_client)
    result, output, summary, [dossier] = review(paper, options=("--mode", "openai"))
    assert calls == ["Extraction", "ContextAssessment"]
    assert result.exit_code == 2
    assert dossier.mode == "openai"
    assert summary.coverage["scientific_checks_executed"] == 1
    assert summary.coverage["data_profiles_executed"] == 0
    assert summary.verdicts == {"Verified": 1, "Contradicted": 0, "Cannot be assessed": 1}
    assert summary.metrics.api_usage == {
        "attempts": 2,
        "completed_responses": 2,
        "known_input_tokens": 14,
        "known_output_tokens": 6,
        "attempts_without_token_usage": 0,
    }
    assert summary.metrics.api_cost is None
    for trace in (output / "papers" / dossier.manifest.paper_id / "provider").glob("*.json"):
        assert "synthetic-test-key" not in trace.read_text()
