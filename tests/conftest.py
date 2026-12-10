from pathlib import Path

import pytest
from typer.testing import CliRunner

from paper_audit.cli import app
from paper_audit.contracts import CollectionSummary, ReviewDossier

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "synthetic"


@pytest.fixture
def review(tmp_path):
    def run(source, *, name="audit", options=()):
        output = tmp_path / name
        result = CliRunner().invoke(
            app,
            [
                "review",
                "--input",
                str(source),
                "--output",
                str(output),
                *options,
            ],
        )
        assert result.exit_code in {0, 2, 3}, result.output
        summary = CollectionSummary.model_validate_json((output / "collection.json").read_bytes())
        dossiers = [
            ReviewDossier.model_validate_json(
                (output / "papers" / p["paper_id"] / "dossier.json").read_bytes()
            )
            for p in summary.papers
        ]
        return result, output, summary, dossiers

    return run
