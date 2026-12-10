import csv
import os
import re
import stat
import zipfile
from pathlib import Path

from .contracts import FileEntry, PaperManifest
from .settings import Settings
from .storage import file_digest, identifier, inside, safe_relative

CORRECTION = re.compile(
    r"^(?:(?:author|publisher)[ _-]+)?(?:correction|erratum|corrigendum|"
    r"retraction|reanalysis|replication|commentary)(?:$|[ _-])",
    re.I,
)
EXCLUDED_DIRECTORIES = {"corrections", "retractions", "replications", "reviews", "reanalyses"}
CODE = {".py": "Python", ".r": "R", ".jl": "Julia", ".m": "MATLAB", ".do": "Stata"}
TABLES = {".csv", ".tsv", ".xlsx", ".xls", ".rds", ".rda", ".rdata"}
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
TEXT = {".txt", ".md", ".rd"}
PRIMARY_NAMES = (
    "paper.pdf",
    "article.pdf",
    "manuscript.pdf",
    "paper.md",
    "article.md",
    "manuscript.md",
    "paper.txt",
    "article.txt",
)
IGNORED = {".git", ".venv", "__MACOSX", "outputs", ".pytest_cache", "__pycache__"}


def extract_zip(path: Path, target: Path, settings: Settings):
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > settings.max_files:
            raise ValueError("ZIP member count exceeds budget")
        size = 0
        seen = set()
        for entry in entries:
            member = safe_relative(entry.filename)
            if member in seen or stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError("ZIP contains a duplicate or symbolic link")
            seen.add(member)
            size += entry.file_size
            if size > settings.max_total_bytes or entry.file_size > settings.max_file_bytes:
                raise ValueError("ZIP exceeds the extraction byte budget")
        for entry in entries:
            destination = inside(target, entry.filename)
            if entry.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as source, destination.open("xb") as output:
                remaining = entry.file_size
                while block := source.read(1024 * 1024):
                    remaining -= len(block)
                    if remaining < 0:
                        raise ValueError("ZIP expanded beyond declared size")
                    output.write(block)


def exclusion(relative: Path) -> str | None:
    if CORRECTION.match(relative.stem) or any(
        part.casefold() in EXCLUDED_DIRECTORIES for part in relative.parts[:-1]
    ):
        return "Separated correction, comment, retraction or secondary review"
    return None


def classify(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix in TABLES:
        return "table"
    if suffix in CODE:
        return "code"
    if suffix in IMAGES:
        return "figure"
    if suffix in TEXT or path.name.upper() in {"LICENSE", "DESCRIPTION", "README"}:
        return "text"
    return "other"


def primary_of(root: Path) -> tuple[str | None, list[str]]:
    files = {
        p.name.lower(): p.name for p in sorted(root.iterdir()) if p.is_file() and not p.is_symlink()
    }
    named = [files[name] for name in PRIMARY_NAMES if name in files]
    if named:
        return named[0], (
            [f"Multiple primary candidates: {', '.join(named)}"] if len(named) > 1 else []
        )
    candidates = [
        name
        for name in files.values()
        if Path(name).suffix.casefold() == ".pdf"
        and exclusion(Path(name)) is None
        and not re.search(r"supplement|appendix|checklist|reporting|protocol", name, re.I)
    ]
    if len(candidates) == 1:
        return candidates[0], []
    if len(candidates) > 1:
        return None, [f"Ambiguous primary PDF: {', '.join(candidates)}"]
    return None, []


def discover(root: Path):
    papers = []

    def search(path):
        primary, notes = primary_of(path)
        if primary:
            papers.append((path, primary, notes))
            return
        count = len(papers)
        for child in sorted(path.iterdir()):
            if child.is_dir() and not child.is_symlink() and child.name not in IGNORED:
                search(child)
        if notes or (
            count == len(papers)
            and any(
                entry.is_file() and classify(entry) in {"table", "code"} for entry in path.iterdir()
            )
            and path.name.casefold() not in {"data", "code", "supplements"}
        ):
            papers.append((path, primary, notes or ["No primary manuscript identified"]))

    search(root)
    return papers or [(root, None, ["No primary manuscript identified"])]


def source_catalog(root: Path, paper: Path) -> dict:
    catalog = {}
    for directory in (root, paper.parent, paper):
        location = directory / "sources.csv"
        if not location.is_file() or location.is_symlink() or location.stat().st_size > 2**20:
            continue
        with location.open(encoding="utf-8-sig", newline="") as file:
            for raw in csv.DictReader(file):
                expected = raw.get("sha256", "").lower()
                name = raw.get("path") or raw.get("file") or raw.get("relative_path") or ""
                try:
                    entry = inside(directory, name)
                except ValueError:
                    continue
                if entry.is_relative_to(paper) and re.fullmatch(r"[0-9a-f]{64}", expected):
                    catalog[(entry.relative_to(paper).as_posix(), expected)] = raw
    return catalog


def inventory(root: Path, paper: Path, primary: str | None, notes: list[str], settings: Settings):
    relative = paper.relative_to(root).as_posix()
    paper_id = identifier("p", relative if paper != root else paper.name)
    files = []
    total = 0
    catalog = source_catalog(root, paper)
    for parent, dirs, names in os.walk(paper, followlinks=False):
        dirs[:] = sorted(name for name in dirs if name not in IGNORED)
        links = [name for name in dirs if (Path(parent) / name).is_symlink()]
        dirs[:] = [name for name in dirs if name not in links]
        for name in sorted(names + links):
            path = Path(parent) / name
            rel = path.relative_to(paper).as_posix()
            kind = classify(path)
            data_class = "unknown" if kind == "table" else "documentation"
            size = path.lstat().st_size
            reason = exclusion(Path(rel))
            sha = None
            if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
                reason = "Symbolic link or non-regular file"
            elif (
                len(files) >= settings.max_files
                or size > settings.max_file_bytes
                or total + size > settings.max_total_bytes
            ):
                reason = "File count or byte budget exceeded"
            else:
                total += size
                sha = file_digest(path)
            source = "Supplied local file"
            raw = catalog.get((rel, sha))
            if raw:
                category = raw.get("type", "") or raw.get("material_type", "")
                annotation = category + " " + (raw.get("description") or "")
                source += f"; matched catalog label: {category}"
                if re.search(
                    r"transcri|extract|derived from|from (?:table|figure)", annotation, re.I
                ):
                    data_class = "transcribed"
                elif re.search(r"processed", annotation, re.I):
                    data_class = "processed"
                elif re.search(r"aggregat|summary", annotation, re.I):
                    data_class = "aggregate"
            path_parts = Path(rel).parts
            if kind == "table" and re.search(r"(?:^|_)(table|figure|reported)_", path.stem, re.I):
                # A name is a warning, never sufficient to certify raw provenance.
                source += "; result-like filename"
            if name.lower().startswith("readme") or name in {
                "sources.csv",
                "DESCRIPTION",
                "LICENSE",
            }:
                reason = (
                    reason or "Documentation for provenance only; excluded from scientific context"
                )
            if any(part.startswith(".") for part in path_parts):
                reason = reason or "Hidden package file"
            files.append(
                FileEntry(
                    file_id=identifier("f", [paper_id, rel, sha]),
                    path=rel,
                    size=size,
                    sha256=sha,
                    kind=kind,
                    provenance=source,
                    data_class=data_class,
                    allowed=reason is None,
                    state="excluded" if reason else "pending",
                    reason=reason,
                )
            )
    fingerprint = identifier("inputs", [(f.path, f.sha256, f.size, f.reason) for f in files])
    return PaperManifest(
        paper_id=paper_id,
        source=relative,
        primary=primary,
        files=files,
        fingerprint=fingerprint,
        issues=notes,
    )
