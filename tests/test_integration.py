import json
import shutil
from pathlib import Path
from zipfile import ZipFile

import pytest
from generalization_fixtures import make_pdf, pdf_cases, renamed_case, workbook_case, wrapped_case
from typer.testing import CliRunner

from paper_audit.cli import app
from paper_audit.contracts import Scope, Verdict
from paper_audit.settings import Settings
from paper_audit.storage import file_digest
from paper_audit.validation import validate_dossier

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "synthetic"


def by_name(dossiers):
    return {d.manifest.source: d for d in dossiers}


def test_public_synthetic_suite(review):
    _, output, summary, dossiers = review(FIXTURES)
    assert summary.detected == summary.dossiers == 6
    assert summary.states == {"partial": 6, "complete": 0, "failed": 0}
    expected = {
        "01_devices": {
            (Scope.INTERNAL, Verdict.VERIFIED),
            (Scope.INTERNAL, Verdict.CONTRADICTED),
            (Scope.REPRODUCTION, Verdict.UNKNOWN),
        },
        "02_regression": {(Scope.REPRODUCTION, Verdict.VERIFIED)},
        "03_calibration": {(Scope.REPRODUCTION, Verdict.VERIFIED)},
        "04_grouped": {(Scope.REPRODUCTION, Verdict.UNKNOWN)},
        "05_theory": {(Scope.REPRODUCTION, Verdict.UNKNOWN)},
        "06_transcribed": {(Scope.REPRODUCTION, Verdict.UNKNOWN)},
    }
    for dossier in dossiers:
        findings = {(f.scope, f.verdict) for f in dossier.findings}
        assert findings == expected[dossier.manifest.source]
        assert all(f.evidence_ids for f in dossier.findings)
    data = by_name(dossiers)["03_calibration"]
    item = next(
        e for e in data.evidence if e.location.kind == "csv" and e.location.records == (2, 2)
    )
    assert (item.location.start, item.location.end) == (2, 3)
    assert "*12.0*" not in data.summary
    assert any(result.value == "12.0" for result in data.results)
    assert summary.coverage == {
        "claims_identified": 7,
        "subclaims": 2,
        "scientific_checks_executed": 4,
        "data_profiles_executed": 4,
        "code_executions": 0,
    }
    assert summary.verdicts == {"Verified": 3, "Contradicted": 1, "Cannot be assessed": 5}
    assert summary.metrics.api_usage["attempts"] == 0
    assert summary.metrics.api_cost == 0
    assert summary.metrics.compute_cost is None
    runner = CliRunner()
    check = runner.invoke(app, ["validate", "--output", str(output), "--input", str(FIXTURES)])
    assert check.exit_code == 0, check.output


def test_rename_and_missing_evidence(tmp_path, review):
    paper = tmp_path / "unfamiliar-folder"
    renamed_case(paper)
    _, _, _, [normal] = review(paper)
    assert normal.findings[0].verdict == Verdict.VERIFIED
    (paper / "widths.csv").unlink()
    _, _, _, [missing] = review(paper, name="missing")
    assert missing.findings[0].verdict == Verdict.UNKNOWN
    assert "No unique complete table" in missing.findings[0].reason


def test_valid_checkpoint_and_changed_input(tmp_path, review):
    paper = tmp_path / "specimen"
    shutil.copytree(FIXTURES / "01_devices", paper)
    _, output, summary, _ = review(paper)
    runner = CliRunner()
    args = ["review", "--input", str(paper), "--output", str(output), "--resume"]
    result = runner.invoke(app, args)
    assert result.exit_code == 2, result.output
    metrics = json.loads((output / "metrics.json").read_bytes())
    assert metrics["cache_hit"]
    assert summary.run_id == metrics["run_id"]
    with (paper / "paper.md").open("a") as f:
        f.write("\nAdditional input.\n")
    denied = runner.invoke(app, args)
    assert denied.exit_code == 1
    assert "resume rejected" in denied.output


def test_reserved_workbook_with_title_and_wrong_group(tmp_path, review):
    paper = tmp_path / "archaeology"
    workbook_case(paper, "Valley")
    _, _, _, [wrong] = review(paper)
    assert wrong.findings[0].verdict == Verdict.UNKNOWN
    workbook_case(paper, "Ridge")
    _, _, _, [exact] = review(paper, name="right-group")
    assert exact.findings[0].verdict == Verdict.VERIFIED
    source = next(
        e for e in exact.evidence if e.location.kind == "excel" and e.location.cells == "A1:B5"
    )
    assert source.location.header_row == 2
    assert source.location.sheet == "Ridge"


def test_reserved_pdf_and_corrupt_neighbor(tmp_path, review):
    root = tmp_path / "new-collection"
    pdf_cases(root)
    result, output, summary, [tides, damaged] = review(root)
    assert result.exit_code == 3
    assert summary.states["failed"] == 1
    assert damaged.state == "failed"
    assert any(f.scope == Scope.INTERNAL and f.verdict == Verdict.VERIFIED for f in tides.findings)
    assert all("UNAUTHORIZED_MARKER" not in e.content for e in tides.evidence)
    assert all(f.state == "excluded" for f in tides.manifest.files if f.path != "paper.pdf")
    pdf = next(e for e in tides.evidence if "7 of 20" in e.content)
    assert pdf.location.page == 1 and pdf.location.bbox[0] == 72
    directory = output / "papers" / tides.manifest.paper_id
    for bad_location in (pdf.location.model_copy(update={"page": 999}),):
        modified = tides.model_copy(deep=True)
        bad_item = next(e for e in modified.evidence if e.evidence_id == pdf.evidence_id)
        bad_item.location = bad_location
        with pytest.raises(ValueError, match="evidence identity"):
            validate_dossier(modified, directory)
    assert "<script>" not in (directory / "dossier.html").read_text()


def test_ocr_ambiguity_and_missing_provider(tmp_path, review, monkeypatch):
    paper = tmp_path / "ocr"
    paper.mkdir()
    make_pdf(paper / "paper.pdf", ["synthetic scan model"])
    monkeypatch.setattr("paper_audit.readers.shutil.which", lambda _: None)
    _, _, _, [dossier] = review(paper)
    assert any("OCR unavailable" in note for note in dossier.diagnostics)
    assert not dossier.findings
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = CliRunner().invoke(
        app,
        [
            "review",
            "--input",
            str(paper),
            "--output",
            str(tmp_path / "no-key"),
            "--mode",
            "openai",
        ],
    )
    assert result.exit_code == 1 and "OPENAI_API_KEY" in result.output


def test_zip_rejects_traversal_and_opens_valid_wrapper(tmp_path, review):
    unsafe = tmp_path / "unsafe.zip"
    with ZipFile(unsafe, "w") as zipped:
        zipped.writestr("../outside.txt", "x")
    result = CliRunner().invoke(
        app,
        [
            "review",
            "--input",
            str(unsafe),
            "--output",
            str(tmp_path / "unsafe-out"),
        ],
    )
    assert result.exit_code == 1
    assert not (tmp_path / "outside.txt").exists()
    safe = tmp_path / "valid.zip"
    wrapped_case(safe)
    _, _, _, [dossier] = review(safe)
    assert dossier.state == "partial"
    assert len(dossier.findings) == 4


def test_tampered_original_rejected(tmp_path, review):
    paper = tmp_path / "sample"
    shutil.copytree(FIXTURES / "01_devices", paper)
    _, output, _, [dossier] = review(paper)
    assert file_digest(paper / "paper.md") == dossier.manifest.files[0].sha256
    (paper / "paper.md").write_text("## Results\nThe real input changed.\n")
    result = CliRunner().invoke(app, ["validate", "--output", str(output), "--input", str(paper)])
    assert result.exit_code == 1
    assert "original inputs do not match" in result.output


def test_unknown_price_and_no_double_count():
    from paper_audit.provider import cost
    from paper_audit.settings import Price

    usage = {
        "input_tokens": 100,
        "input_tokens_details": {"cached_tokens": 25},
        "output_tokens": 50,
    }
    calls = [{"returned_model": "example", "usage": usage}]
    total, known, estimated, reason = cost(calls, Settings())
    assert total is None and known == 0 and estimated is None and reason
    settings = Settings(
        pricing={
            "example": Price(
                input_per_million=2,
                cached_input_per_million=1,
                output_per_million=4,
                date="2026-01-01",
                source="synthetic rate",
                estimated=False,
            )
        }
    )
    assert cost(calls, settings) == (0.000375, 0.000375, None, None)


def test_opt_in_download_stores_exact_citation_and_hash(tmp_path, review, monkeypatch):
    from paper_audit import acquisition

    paper = tmp_path / "unknown"
    paper.mkdir()
    (paper / "paper.md").write_text(
        "## Methods\nThe dataset is publicly archived as data at https://data.example.org/study.csv.\n"
        "## Results\nWe observed 1 of 2 instruments (50%) operating.\n"
    )
    (paper / "README.md").write_text("Download https://external.example.org/unrelated.csv\n")
    settings = tmp_path / "config.yaml"
    settings.write_text("allow_downloads: true\n")
    calls = []

    def fixture_fetch(url, limit):
        calls.append(url)
        assert limit >= 24
        return b"id,width\na,12\nb,13\n", [url]

    monkeypatch.setattr(acquisition, "fetch", fixture_fetch)
    _, output, _, [dossier] = review(paper, options=("--config", str(settings)))
    directory = output / "papers" / dossier.manifest.paper_id
    ledger = json.loads((directory / "acquisition.json").read_bytes())
    assert calls == ["https://data.example.org/study.csv"]
    assert len(ledger) == 1 and ledger[0]["status"] == "read"
    assert ledger[0]["sha256"] == file_digest(directory / ledger[0]["path"])
    result = CliRunner().invoke(app, ["validate", "--output", str(output), "--input", str(paper)])
    assert result.exit_code == 0, result.output
