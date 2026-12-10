from collections import Counter

import fcntl
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from .contracts import CollectionSummary, ReviewDossier
from .inputs import discover, extract_zip, inventory
from .pipeline import run
from .provider import assert_configured
from .readers import ReadContext, ingest
from .reports import render
from .sandbox import docker_info
from .settings import Settings, load
from .storage import file_digest, inside
from .validation import source_key, validate_dossier

app = typer.Typer(no_args_is_help=True, add_completion=False)
Config = Annotated[Path | None, typer.Option("--config", exists=True, dir_okay=False)]


@contextmanager
def source(path, settings):
    path = path.resolve()
    if path.is_dir():
        yield path
    elif path.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory(prefix="paper-audit-input-") as temporary:
            target = Path(temporary)
            extract_zip(path, target, settings)
            wrappers = list(target.iterdir())
            yield wrappers[0] if len(wrappers) == 1 and wrappers[0].is_dir() else target
    else:
        raise ValueError("input must be a directory or ZIP file")


def execute(input_path, output, config, mode, resume, inspect_only):
    try:
        settings = load(config, mode)
        assert_configured(settings)
        output = output.resolve()
        if input_path.is_dir() and output.is_relative_to(input_path.resolve()):
            raise ValueError("output must be outside the input tree")
        output.mkdir(parents=True, exist_ok=True)
        with inside(output, ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with source(input_path, settings) as root:
                summary = run(root, output, settings, resume=resume, inspect=inspect_only)
        typer.echo(f"{summary.dossiers}/{summary.detected} dossiers · {summary.states} · {output}")
        if summary.states["failed"]:
            raise typer.Exit(3)
        if not inspect_only and summary.states["partial"]:
            raise typer.Exit(2)
    except (ValueError, KeyError, OSError) as error:
        typer.echo(f"PaperAudit: {error}", err=True)
        raise typer.Exit(1) from None


@app.command()
def review(
    input_path: Annotated[Path, typer.Option("--input", exists=True)],
    output: Annotated[Path, typer.Option("--output")],
    config: Config = None,
    mode: Annotated[str | None, typer.Option(help="offline, openai or gemini")] = None,
    resume: bool = False,
):
    """Review a paper or collection and write traceable dossiers."""
    execute(input_path, output, config, mode, resume, False)


@app.command()
def inspect(
    input_path: Annotated[Path, typer.Option("--input", exists=True)],
    output: Annotated[Path, typer.Option("--output")],
    config: Config = None,
):
    """Inventory and extract local evidence without claim review."""
    execute(input_path, output, config, "offline", False, True)


@app.command()
def doctor(config: Config = None):
    """Report optional capabilities and provider configuration without exposing secrets."""
    settings = load(config)
    names = settings.model_names()
    docker = docker_info()
    typer.echo(
        json.dumps(
            {
                "mode": settings.mode,
                "openai_key_configured": bool(os.getenv("OPENAI_API_KEY")),
                "gemini_key_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
                "fast_model_configured": bool(os.getenv("PAPER_AUDIT_MODEL_FAST", "").strip()),
                "models": names,
                "tesseract": bool(shutil.which("tesseract")),
                "ocr_enabled": settings.ocr,
                "ocr_language": settings.ocr_language,
                "rscript_native": bool(shutil.which("Rscript")),
                "r_isolated_image": settings.r_image,
                "docker_server": docker,
                "docker_image": settings.docker_image,
                "execute_code": settings.execute_code,
                "allow_downloads": settings.allow_downloads,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


@app.command()
def validate(
    output: Annotated[Path, typer.Option("--output", exists=True, file_okay=False)],
    input_path: Annotated[Path | None, typer.Option("--input", exists=True)] = None,
    regenerate: bool = False,
):
    """Validate dossiers, optionally replay original source locators and render reports."""
    try:
        summary = CollectionSummary.model_validate_json((output / "collection.json").read_bytes())
        marker = json.loads((output / "run.json").read_bytes())
        if marker["run_id"] != summary.run_id:
            raise ValueError("run identifier mismatch")
        settings = Settings.model_validate(marker["configuration"])
        loaded = []
        for entry in summary.papers:
            directory = inside(output, f"papers/{entry['paper_id']}")
            dossier = ReviewDossier.model_validate_json((directory / "dossier.json").read_bytes())
            if dossier.run_id != summary.run_id or dossier.manifest.paper_id != entry["paper_id"]:
                raise ValueError("dossier index mismatch")
            loaded.append((dossier, directory))

        counts = Counter(dossier.state for dossier, _ in loaded)
        dossiers_by_id = {d.manifest.paper_id: d for d, _ in loaded}
        if (
            summary.detected != summary.dossiers
            or summary.dossiers != len(dossiers_by_id)
            or any(
                summary.states[state] != counts[state]
                for state in ("complete", "partial", "failed")
            )
        ):
            raise ValueError("collection coverage is inconsistent with its dossiers")
        references = [*summary.important_findings, *summary.evidence_needed]
        references.extend(side for item in summary.incompatibilities for side in item["papers"])
        references.extend(side for item in summary.shared_data for side in item["files"])
        for reference in references:
            dossier = dossiers_by_id[reference["paper_id"]]
            known = {e.evidence_id for e in dossier.evidence}
            if not set(reference["evidence_ids"]) <= known:
                raise ValueError("collection cites evidence outside its source dossier")

        def apply(replays):
            for dossier, directory in loaded:
                replay = None
                if replays is not None:
                    manifest, replay = replays[dossier.manifest.paper_id]
                    if manifest.fingerprint != dossier.manifest.fingerprint:
                        raise ValueError("original inputs do not match the inventoried run")
                public_files = [
                    f
                    for f in dossier.manifest.files
                    if f.provenance.startswith("Public resource cited by ")
                ]
                if public_files:
                    ledger = json.loads((directory / "acquisition.json").read_bytes())
                    cited = {e.evidence_id: e for e in dossier.evidence}
                    for f in public_files:
                        if file_digest(inside(directory, f.path)) != f.sha256:
                            raise ValueError(
                                "downloaded artifact does not match its registered hash"
                            )
                        record = next(
                            (
                                r
                                for r in ledger
                                if r.get("path") == f.path and r.get("sha256") == f.sha256
                            ),
                            None,
                        )
                        if not record or record["url"] not in cited[record["citation"]].content:
                            raise ValueError("downloaded evidence lacks a registered citation")
                    if replay is not None:
                        public_manifest = dossier.manifest.model_copy(
                            deep=True, update={"files": public_files}
                        )
                        additions, _ = ingest(
                            ReadContext(directory, public_manifest, settings, None)
                        )
                        replay.update(source_key(e) for e in additions)
                validate_dossier(dossier, directory, replay)
                if regenerate:
                    render(dossier, directory)

        if input_path:
            with source(input_path, settings) as root:
                replays = {}
                for paper, primary, diagnostics in discover(root):
                    manifest = inventory(root, paper, primary, diagnostics, settings)
                    evidence, _ = ingest(ReadContext(paper, manifest, settings, None))
                    replays[manifest.paper_id] = (manifest, {source_key(e) for e in evidence})
                apply(replays)
        else:
            apply(None)
        typer.echo(
            f"Validated {len(loaded)} dossiers"
            + (" against original sources" if input_path else "")
        )
    except (ValueError, KeyError, OSError) as error:
        typer.echo(f"Validation failed: {error}", err=True)
        raise typer.Exit(1) from None


def main():
    app()
