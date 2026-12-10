"""Guard outcome identity independently of a matching number or unit."""

import pytest

from paper_audit.contracts import Verdict
from paper_audit.provider import Candidate, ClaimGroup, ClaimGroups, consolidate


@pytest.fixture
def weight_study(tmp_path):
    def make(statement, column, definition):
        paper = tmp_path / "weight-study"
        paper.mkdir()
        (paper / "paper.md").write_text(f"## Results\n{statement}\n", encoding="utf-8")
        (paper / "protocol.md").write_text(
            "The raw measurements for coastal volunteers are in study.csv.\n"
            "The primary statistic was the arithmetic average.\n"
            "Each participant contributed exactly one observation.\n"
            "Every record was included without filtering.\n"
            "No observations were missing.\n",
            encoding="utf-8",
        )
        (paper / "dictionary.md").write_text(
            f"Codebook for study.csv.\n{definition}\n", encoding="utf-8"
        )
        (paper / "study.csv").write_text(
            f"participant,{column}\na,69\nb,70\nc,71\n", encoding="utf-8"
        )
        return paper

    return make


@pytest.mark.parametrize(
    ("column", "definition"),
    [
        ("measure", "measure: body weight change (kg)."),
        ("body_weight", "body_weight: change in body weight (kg)."),
        (
            "measure",
            "Change in body weight is recorded in column measure.\nMeasure is stored in kg.",
        ),
    ],
)
def test_weight_change_cannot_verify_absolute_weight(review, weight_study, column, definition):
    paper = weight_study(
        "For coastal volunteers, the mean of body weight was 70 kg.", column, definition
    )
    _, _, summary, [dossier] = review(paper)
    [finding] = dossier.findings
    assert finding.verdict is Verdict.UNKNOWN, finding.reason
    assert finding.abstention.value == "scientific_ambiguity"
    assert summary.coverage["scientific_checks_executed"] == 0


@pytest.mark.parametrize(
    "statement",
    [
        "For coastal volunteers, the mean of change in body weight was 70 kg.",
        "Among coastal volunteers, change in body weight averaged 70 kilograms.",
    ],
)
def test_documented_equivalent_weight_change_can_be_verified(review, weight_study, statement):
    paper = weight_study(statement, "measure", "measure: body weight change (kg).")
    _, _, summary, [dossier] = review(paper)
    [finding] = dossier.findings
    assert finding.verdict is Verdict.VERIFIED, finding.reason
    assert summary.coverage["scientific_checks_executed"] == 1
    [result] = [result for result in dossier.results if result.plan_id == finding.plan_id]
    assert float(result.value) == pytest.approx(70)


class SpuriousGrouping:
    remaining = 1

    def ask(self, prompt, payload, response_model, *, reserve):
        assert prompt == "consolidate"
        return ClaimGroups(groups=[ClaimGroup(representative=0, equivalents=[1])])


def candidate(evidence_id, quote, outcome):
    return Candidate(
        evidence_id=evidence_id,
        quote=quote,
        importance="central",
        population="coastal volunteers",
        outcome=outcome,
        comparison=None,
        unit="kg",
        conditions=None,
    )


def test_equivalent_phrasings_share_both_source_citations():
    first = candidate(
        "e-first", "For coastal volunteers, the mean of weight change was 2 kg.", "weight change"
    )
    second = candidate(
        "e-second",
        "Average change in body weight among coastal volunteers reached 2 kilograms.",
        "change in body weight",
    )
    [merged] = consolidate(SpuriousGrouping(), [first, second], 8000, 0, [])
    assert merged.quote == first.quote
    assert [(s.evidence_id, s.quote) for s in merged.supporting_sources] == [
        (second.evidence_id, second.quote)
    ]


@pytest.mark.parametrize(
    "other",
    [
        "For coastal volunteers, the mean of weight change was 70 kg.",
        "For coastal volunteers, the mean of body weight was 70 kg at baseline.",
    ],
)
def test_consolidation_does_not_drop_distinct_estimands(other):
    first = candidate(
        "e-first", "For coastal volunteers, the mean of body weight was 70 kg.", "body weight"
    )
    # The grouping and metadata can be wrong. The literal quotes remain authoritative.
    second = candidate("e-second", other, "body weight")
    assert consolidate(SpuriousGrouping(), [first, second], 8000, 0, []) == [first, second]


def test_proposal_cannot_omit_codebook_that_conflicts_with_header(weight_study):
    from paper_audit.contracts import Binding
    from paper_audit.inputs import inventory
    from paper_audit.planning import make_claim, model_plan
    from paper_audit.readers import ReadContext, ingest
    from paper_audit.settings import Settings

    statement = "For coastal volunteers, the mean of body weight was 70 kg."
    paper = weight_study(statement, "body_weight", "body_weight: change in body weight (kg).")
    method = (
        "The mean for coastal volunteers was calculated from study.csv with 3 raw rows, "
        "one independent row per participant, all rows, no missing values. "
        "The column body_weight is measured in kg."
    )
    (paper / "protocol.md").write_text(method, encoding="utf-8")
    settings = Settings()
    manifest = inventory(paper, paper, "paper.md", [], settings)
    entries, tables = ingest(ReadContext(paper, manifest, settings, None))
    source = next(e for e in entries if e.content == statement)
    method_source = next(e for e in entries if e.content == method)
    claim = make_claim(manifest, source, statement)
    suggestion = Binding(
        claim_id=claim.claim_id,
        table_id=next(iter(tables)),
        method="mean",
        published="70",
        population="coastal volunteers",
        unit="kg",
        field="body_weight",
        other=None,
        comparison=None,
        identifier="participant",
        rows=3,
        method_id=method_source.evidence_id,
        method_quote=method,
    )
    lookup = {e.evidence_id: e for e in entries}
    plan = model_plan(claim, suggestion, lookup, tables, set(lookup))
    assert plan.abstention.value == "scientific_ambiguity"
    assert any("describes change in body weight" in reason for reason in plan.missing)
    dictionary_anchor = next(
        e for e in entries if e.content.endswith("change in body weight (kg).")
    )
    assert dictionary_anchor.evidence_id in plan.input_ids
