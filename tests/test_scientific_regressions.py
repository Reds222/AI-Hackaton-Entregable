"""Regression checks for verdicts at the scientific comparison boundary."""

import pytest

from paper_audit.contracts import Scope, Verdict
from paper_audit.inputs import inventory
from paper_audit.planning import anchored_ratio, make_claim, model_plan
from paper_audit.provider import Binding
from paper_audit.readers import ReadContext, ingest
from paper_audit.science import execute
from paper_audit.settings import Settings
from paper_audit.validation import classify


def check_measurement(
    root, *, published, outcome, unit, citation, field, other=None, method="mean"
):
    (root / "paper.md").write_text(f"## Methods\n{citation}\n## Results\n{published}\n")
    settings = Settings()
    manifest = inventory(root, root, "paper.md", [], settings)
    sources, tables = ingest(ReadContext(root, manifest, settings, None))
    lookup = {e.evidence_id: e for e in sources}
    methods = next(e for e in sources if e.content == citation)
    result = next(e for e in sources if e.content == published)
    claim = make_claim(
        manifest, result, published, population="coastal volunteers", outcome=outcome
    )
    suggestion = Binding(
        claim_id=claim.claim_id,
        method_id=methods.evidence_id,
        method_quote=citation,
        table_id=next(iter(tables)),
        method=method,
        published="1.00" if method == "auc" else "170",
        population="coastal volunteers",
        unit=unit,
        field=field,
        other=other,
        comparison=None,
        identifier="participant",
        rows=3,
    )
    plan = model_plan(claim, suggestion, lookup, tables, {methods.evidence_id})
    if plan is None:
        return None, None, None
    calculated = execute(plan, tables)
    return plan, calculated, classify(claim, plan, calculated, lookup)


HEIGHT_METHOD = (
    "The mean of stature for coastal volunteers was calculated from observations.csv with "
    "3 raw rows, one independent row per participant, all rows, no missing values."
)


def test_do_not_compare_mass_with_stature(tmp_path):
    (tmp_path / "observations.csv").write_text("participant,stature\na,168\nb,170\nc,172\n")
    _, result, finding = check_measurement(
        tmp_path,
        published="For coastal volunteers, the mean of body weight was 170 kg.",
        outcome="body weight",
        unit="kg",
        citation=HEIGHT_METHOD + " Stature is measured in cm.",
        field="stature",
    )
    assert result is not None and result.state == "blocked", (result, finding)
    assert finding.verdict == Verdict.UNKNOWN
    assert finding.abstention.value == "scientific_ambiguity"
    assert "stature" in finding.reason and "body weight" in finding.reason


def test_equivalent_height_units_compare_at_published_scale(tmp_path):
    (tmp_path / "observations.csv").write_text("participant,stature\na,1.68\nb,1.70\nc,1.72\n")
    _, result, finding = check_measurement(
        tmp_path,
        published="For coastal volunteers, the mean of stature was 170 cm.",
        outcome="stature",
        unit="cm",
        citation=HEIGHT_METHOD + " Stature is measured in m.",
        field="stature",
    )
    assert finding is not None and finding.verdict == Verdict.VERIFIED, (result, finding)
    assert float(result.value) == pytest.approx(170)


@pytest.mark.parametrize(
    "expression", ["3.5/10 (35%)", "-5/10 (-50%)", "3e5/10 (50%)", "3/1e2 (3%)"]
)
def test_integer_ratio_rejects_entire_noninteger_expression(expression):
    assert anchored_ratio(f"The manuscript reports {expression}.") is None


def test_auc_recalculates_supplied_scores_without_training(tmp_path):
    (tmp_path / "observations.csv").write_text(
        "participant,event,score\na,0,0.32\nb,1,0.91\nc,0,0.12\n"
    )
    citation = (
        "ROC AUC of event using supplied scores score for coastal volunteers was calculated "
        "from observations.csv with 3 raw rows, one independent row per participant, all rows, "
        "no missing values."
    )
    plan, result, finding = check_measurement(
        tmp_path,
        published="For coastal volunteers, the ROC AUC of event was 1.00 unitless.",
        outcome="event",
        unit="unitless",
        citation=citation,
        field="event",
        other="score",
        method="auc",
    )
    assert plan is not None and plan.scope == Scope.AGGREGATE
    assert result.state == "executed" and finding.verdict == Verdict.VERIFIED, (result, finding)
    assert float(result.value) == pytest.approx(1.0)
    assert "model fitting was not repeated" in result.details["estimand"]


@pytest.mark.parametrize(
    ("options", "verdict", "cause", "phrase"),
    [
        ({}, Verdict.VERIFIED, None, "published 170"),
        ({"wrong_outcome": True}, Verdict.UNKNOWN, "scientific_ambiguity", "No column"),
        ({"missing_unit": True}, Verdict.UNKNOWN, "missing_material", "original unit"),
        ({"wrong_population": True}, Verdict.UNKNOWN, "scientific_ambiguity", "population"),
    ],
)
def test_distributed_sources_and_changed_wording(tmp_path, review, options, verdict, cause, phrase):
    from generalization_fixtures import distributed_case

    paper = tmp_path / "unseen-field-study"
    distributed_case(paper, **options)
    result, output, summary, [dossier] = review(paper)
    assert result.exit_code == 2
    assert len(dossier.claims) == 1
    assert dossier.claim_coverage["heuristic_candidates"] > dossier.claim_coverage["main_claims"]
    assert len(dossier.summary.split()) <= 150
    assert dossier.summary_sources[0].quote == dossier.claims[0].text
    assert "comprobaciones" not in dossier.summary
    finding = dossier.findings[0]
    assert (finding.verdict, finding.abstention) == (verdict, cause), finding.reason
    assert phrase in finding.reason
    assert summary.coverage["scientific_checks_executed"] == int(not options)
    assert output.is_dir()
    if not options:
        evidence = {e.evidence_id: e for e in dossier.evidence}
        plan = next(p for p in dossier.plans if p.claim_id == dossier.claims[0].claim_id)
        proof = plan.parameters["binding"]["proof"]
        proof_file_ids = {evidence[item["evidence_id"]].file_id for item in proof}
        proof_files = {f.path for f in dossier.manifest.files if f.file_id in proof_file_ids}
        assert {"study-protocol.md", "field-dictionary.md", "wave_capture.csv"} <= proof_files
        check = next(r for r in dossier.results if r.plan_id == plan.plan_id)
        assert check.details["source_unit"] == "m"
        assert check.details["target_unit"] == "cm"
        assert check.details["conversion_factor"] == "1E+2"


@pytest.mark.parametrize("mode", ["openai", "gemini"])
def test_reserved_api_calls_reach_planning_and_context(tmp_path, review, monkeypatch, mode):
    import json

    import httpx

    from paper_audit.contracts import PlanProof
    from paper_audit.gemini import GeminiProvider
    from paper_audit.provider import Bindings, Candidate, ContextAssessment, Extraction

    paper = tmp_path / "prediction-study"
    paper.mkdir()
    quote = "For ferry passengers, the ROC AUC of incident was 1.00 unitless."
    (paper / "paper.md").write_text(
        "## Abstract\n"
        + "\n".join(f"Fragment {i} " + "unselected procedural text " * 12 for i in range(35))
        + f"\n## Results\n{quote}\n"
    )
    (paper / "trial-notes.md").write_text(
        "The ROC AUC used saved scores rank_prob for ferry passengers in curves.csv.\n"
        "Each case_id contributed a single observation. All records were used without filtering. No observations were missing.\n"
    )
    (paper / "curves.csv").write_text("case_id,incident,rank_prob\na,0,.13\nb,1,.97\nc,0,.07\n")
    config = tmp_path / "budget.yaml"
    config.write_text("max_model_calls: 3\nmodel_chunk_chars: 5000\n")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv(
        "PAPER_AUDIT_MODEL_FAST", "gemini-2.5-flash-lite" if mode == "gemini" else "fixture"
    )
    for role in ("REASONING", "VISION"):
        monkeypatch.delenv(f"PAPER_AUDIT_MODEL_{role}", raising=False)
    phases = []

    class Provider:
        def __init__(self, settings, _):
            self.calls = []
            self.models = settings.model_names()
            self.budget = settings.max_model_calls

        @property
        def remaining(self):
            return self.budget - len(self.calls)

        def ask(self, prompt, payload, response_model, role="fast", *, reserve=0):
            assert self.remaining > reserve
            self.calls.append(
                {
                    "status": "completed",
                    "returned_model": "fixture",
                    "usage": {"input_tokens": 5, "output_tokens": 2},
                }
            )
            phases.append(prompt)
            if prompt == "claims":
                anchor = next(row for row in payload if row["text"] == quote)
                return Extraction(
                    claims=[
                        Candidate(
                            evidence_id=anchor["evidence_id"],
                            quote=quote,
                            importance="central",
                            population="ferry passengers",
                            outcome="incident",
                            comparison=None,
                            unit="unitless",
                            conditions=None,
                        )
                    ]
                )
            if prompt == "plans":
                method = next(
                    row for row in payload["sources"] if row["quote"].startswith("The ROC AUC")
                )
                policy = next(
                    row for row in payload["sources"] if row["quote"].startswith("Each case_id")
                )
                rows = next(
                    row for row in payload["sources"] if "3 data records; columns" in row["quote"]
                )
                proof = [
                    PlanProof(requirement=role, evidence_id=row["id"], quote=row["quote"])
                    for row, roles in [
                        (method, ("method", "population", "dataset", "provenance", "predictors")),
                        (policy, ("analysis_unit", "inclusion", "missing")),
                        (rows, ("rows",)),
                    ]
                    for role in roles
                ]
                return Bindings(
                    plans=[
                        Binding(
                            claim_id=payload["claims"][0]["id"],
                            table_id=payload["tables"][0]["id"],
                            method="auc",
                            published="1.00",
                            population="ferry passengers",
                            unit="unitless",
                            field="incident",
                            other="rank_prob",
                            comparison=None,
                            identifier="case_id",
                            rows=3,
                            outcome="incident",
                            proof=proof,
                        )
                    ]
                )
            assert prompt == "context"
            return ContextAssessment(
                evidence_id=payload["evidence_id"],
                quote=quote,
                comparable=True,
                reason="Fixture accepts the documented supplied-score comparison.",
            )

    def mocked_gemini(settings, output):
        fixtures = Provider(settings, output)

        def respond(request):
            assert (
                request.url
                == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent"
            )
            assert request.headers["x-goog-api-key"] == "test-gemini-key"
            body = json.loads(request.content)
            assert body["systemInstruction"]["parts"][0]["text"]
            generation = body["generationConfig"]
            assert generation["maxOutputTokens"] == 3500
            assert generation["responseMimeType"] == "application/json"
            schema = generation["responseJsonSchema"]
            prompt = {"Extraction": "claims", "Bindings": "plans", "ContextAssessment": "context"}[
                schema["title"]
            ]
            payload = json.loads(body["contents"][0]["parts"][0]["text"])
            answer = fixtures.ask(prompt, payload, None)
            return httpx.Response(
                200,
                json={
                    "modelVersion": "gemini-2.5-flash-lite-001",
                    "responseId": f"fixture-{len(phases)}",
                    "usageMetadata": {
                        "promptTokenCount": 5,
                        "cachedContentTokenCount": 1,
                        "candidatesTokenCount": 2,
                        "thoughtsTokenCount": 1,
                        "totalTokenCount": 8,
                    },
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": answer.model_dump_json()}]},
                        }
                    ],
                },
            )

        return GeminiProvider(settings, output, transport=httpx.MockTransport(respond))

    monkeypatch.setattr("paper_audit.pipeline.OpenAIProvider", Provider)
    monkeypatch.setattr("paper_audit.pipeline.GeminiProvider", mocked_gemini)
    result, output, summary, [dossier] = review(
        paper, options=("--mode", mode, "--config", str(config))
    )
    assert result.exit_code == 2
    assert len(dossier.claims) == 1
    assert (
        dossier.claim_coverage["model_reviewed_fragments"]
        < dossier.claim_coverage["eligible_fragments"]
    )
    assert phases == ["claims", "plans", "context"]
    assert dossier.findings[0].scope == Scope.AGGREGATE
    assert dossier.findings[0].verdict == Verdict.VERIFIED, dossier.findings[0].reason
    assert summary.metrics.api_cost is None
    assert summary.metrics.api_usage["known_input_tokens"] == 15
    assert any(limitation.cause.value == "api_or_budget" for limitation in dossier.limitations)
    if mode == "gemini":
        assert summary.metrics.api_usage["known_output_tokens"] == 9
        assert all(
            call["returned_model"] == "gemini-2.5-flash-lite-001"
            for call in dossier.metrics.model_calls
        )
        assert all(call["provider"] == "gemini" for call in dossier.metrics.model_calls)
        traces = list((output / "papers" / dossier.manifest.paper_id / "provider").glob("*.json"))
        assert len(traces) == 3
        assert all("test-gemini-key" not in trace.read_text() for trace in traces)


def test_supported_measurement_requires_dimensionally_compatible_units(tmp_path):
    (tmp_path / "observations.csv").write_text("participant,stature\na,168\nb,170\nc,172\n")
    _, result, finding = check_measurement(
        tmp_path,
        published="For coastal volunteers, the mean of stature was 170 kg.",
        outcome="stature",
        unit="kg",
        citation=HEIGHT_METHOD + " Stature is measured in cm.",
        field="stature",
    )
    assert result.state == "blocked"
    assert finding.verdict == Verdict.UNKNOWN
    assert "different dimensions" in finding.reason


def test_text_cropped_at_gutter_is_not_promoted_to_a_scientific_claim(tmp_path, review):
    from reportlab.pdfgen import canvas

    paper = tmp_path / "two-column-document"
    paper.mkdir()
    doc = canvas.Canvas(str(paper / "paper.pdf"), invariant=True)
    doc.setFont("Helvetica", 9)
    doc.drawString(45, 750, "Abstract")
    doc.drawString(
        45,
        732,
        "Notably, we found a simulated effect in the full-width portion of the page which must not be cut off as a result.",
    )
    for index in range(12):
        y = 705 - index * 13
        doc.drawString(45, y, "Study design material on the left column")
        doc.drawString(320, y, "Study design material on the right column")
    doc.save()
    _, _, _, [dossier] = review(paper)
    assert any(
        "Column crop intersects" in note for item in dossier.evidence for note in item.limitations
    )
    assert all("a simulated effect" not in claim.text for claim in dossier.claims)
    assert "a simulated effect" not in dossier.summary
