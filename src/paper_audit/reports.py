import json
import sqlite3
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape

from .contracts import ReviewDossier
from .storage import atom, plain, write_json
from .validation import index

TEMPLATES = Environment(
    loader=PackageLoader("paper_audit"), autoescape=select_autoescape(["html.j2"])
)


def label(source, location):
    kind = location.kind
    if kind == "pdf":
        printed = f", impresa {location.printed_page}" if location.printed_page else ""
        figure = f", figura {location.figure}" if location.figure else ""
        table = f", tabla detectada {location.table}" if location.table else ""
        return f"{source}, página física {location.page}{printed}{figure}{table}, región {location.bbox}"
    if kind == "excel":
        return f"{source}, hoja {location.sheet}, {location.cells}"
    if kind in {"csv", "text", "code"}:
        bounds = (
            f"{location.start}–{location.end}"
            if location.end != location.start
            else str(location.start)
        )
        return f"{source}, líneas físicas {bounds}"
    if kind == "r_object":
        return f"{source}, objeto {location.name}, {location.rows} filas"
    if kind == "figure":
        return f"{source}, región {location.region}"
    return f"{source} {location.pointer}"


def render(dossier: ReviewDossier, directory: Path):
    files = {f.file_id: f.path for f in dossier.manifest.files}
    labels = {
        e.evidence_id: label(files.get(e.file_id, e.artifact or "Ejecutor"), e.location)
        for e in dossier.evidence
    }
    cited_ids = {key for finding in dossier.findings for key in finding.evidence_ids}
    cited_ids.update(anchor.evidence_id for anchor in dossier.summary_sources)
    cited_ids.update(
        anchor.evidence_id for claim in dossier.claims for anchor in claim.supporting_sources
    )
    cited_ids.update(key for notice in dossier.limitations for key in notice.evidence_ids)
    environment = {
        "dossier": dossier,
        "labels": labels,
        "cause_labels": {
            "missing_material": "Información ausente en el material",
            "scientific_ambiguity": "Ambigüedad científica o de los datos",
            "method_not_implemented": "Método fuera de la implementación",
            "extraction_failed": "Extracción incompleta o fallida",
            "api_or_budget": "API o presupuesto insuficientes",
        },
        "claims": index(dossier.claims, "claim_id"),
        "plans": index(dossier.plans, "plan_id"),
        "results": index(dossier.results, "plan_id"),
        "cited": [e for e in dossier.evidence if e.evidence_id in cited_ids],
        "ancillary": [r for r in dossier.results if r.tool in {"profile", "docker"}],
    }
    for extension in ("md", "html"):
        template = TEMPLATES.overlay(autoescape=(extension == "html")).get_template(
            f"dossier.{extension}.j2"
        )
        atom(directory / f"dossier.{extension}", template.render(**environment) + "\n")


def jsonl(path, rows):
    atom(
        path,
        "".join(json.dumps(plain(row), ensure_ascii=False, allow_nan=False) + "\n" for row in rows),
    )


def save(dossier, directory):
    render(dossier, directory)
    write_json(directory / "manifest.json", dossier.manifest)
    write_json(directory / "metrics.json", dossier.metrics)
    jsonl(directory / "evidence.jsonl", dossier.evidence)
    jsonl(directory / "plans.jsonl", dossier.plans)
    jsonl(directory / "results.jsonl", dossier.results)
    write_json(directory / "dossier.json", dossier)


def sqlite_index(output, dossiers, run_id):
    scratch = output / ".evidence.sqlite.build"
    scratch.unlink(missing_ok=True)
    try:
        with sqlite3.connect(scratch) as connection:
            connection.executescript("""
                CREATE TABLE evidence(run_id TEXT, paper_id TEXT, evidence_id TEXT, record TEXT,
                                      PRIMARY KEY(run_id,paper_id,evidence_id));
                CREATE INDEX evidence_paper_idx ON evidence(paper_id);
                CREATE TABLE datasets(run_id TEXT, paper_id TEXT, file_id TEXT, sha256 TEXT, record TEXT,
                                      PRIMARY KEY(run_id,paper_id,file_id));
            """)
            for dossier in dossiers:
                paper = dossier.manifest.paper_id
                connection.executemany(
                    "INSERT INTO evidence VALUES (?, ?, ?, ?)",
                    ((run_id, paper, e.evidence_id, e.model_dump_json()) for e in dossier.evidence),
                )
                connection.executemany(
                    "INSERT INTO datasets VALUES (?, ?, ?, ?, ?)",
                    (
                        (run_id, paper, f.file_id, f.sha256, f.model_dump_json())
                        for f in dossier.manifest.files
                        if f.kind == "table" and f.allowed
                    ),
                )
        scratch.replace(output / "evidence.sqlite")
    finally:
        scratch.unlink(missing_ok=True)
