import csv
import io
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .contracts import (
    EvidenceItem,
    FigureLocation,
    FileEntry,
    LineLocation,
    ObjectLocation,
    PaperManifest,
    PdfLocation,
    SheetLocation,
)
from .inputs import CODE
from .settings import Settings
from .storage import atom, derived, digest, file_digest, inside

SECTION = re.compile(
    r"^(abstract|background|introduction|methods?|materials and methods|results?|findings|"
    r"discussion|conclusions?|references|bibliography|acknowledg(?:e)?ments|"
    r"data availability|code availability)\b\s*[:.]?\s*(.*)$",
    re.I,
)
SECONDARY_TITLE = re.compile(
    r"^(?:(?:author|publisher)\s+)?(?:corrections?|erratum|corrigendum|retraction|"
    r"editorial\s+expression of concern|commentary)(?:\s*(?::|$)|\s+(?:to|for|of)\s)",
    re.I,
)
CAPTION = re.compile(r"^(?:fig(?:ure)?\.?\s*)([A-Z]?\d+[A-Z]?)\b", re.I)


@dataclass
class DataAsset:
    evidence: EvidenceItem
    frame: pd.DataFrame
    file: FileEntry


@dataclass
class ReadContext:
    root: Path
    manifest: PaperManifest
    settings: Settings
    output: Path | None


def item(ctx, f, location, content, method, limitations=(), artifact=None, artifact_sha256=None):
    return derived(
        EvidenceItem(
            evidence_id="",
            paper_id=ctx.manifest.paper_id,
            file_id=f.file_id,
            sha256=f.sha256,
            location=location,
            content=content,
            extraction=method,
            provenance=f.provenance,
            limitations=list(limitations),
            artifact=artifact,
            artifact_sha256=artifact_sha256,
        )
    )


def numbered_text(ctx, f, path):
    code = path.suffix.casefold() in CODE
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines) > ctx.settings.max_table_rows:
        raise ValueError("line count exceeds limit")
    entry_items = []
    step = 40 if code else 1
    for index in range(0, len(lines), step):
        text = "\n".join(lines[index : index + step])
        if not text.strip():
            continue
        entry_items.append(
            item(
                ctx,
                f,
                LineLocation(
                    kind="code" if code else "text",
                    start=index + 1,
                    end=min(index + step, len(lines)),
                    language=CODE.get(path.suffix.lower()),
                ),
                text,
                "UTF-8 source lines",
            )
        )
    return entry_items


def render(path, page_index):
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(path)
    try:
        page = document[page_index]
        try:
            return page.render(scale=2).to_pil().copy()
        finally:
            page.close()
    finally:
        document.close()


def ocr_page(ctx, f, path, page):
    if not ctx.settings.ocr or not shutil.which("tesseract"):
        ctx.manifest.issues.append(
            f"{f.path} p.{page.page_number}: insufficient text; OCR unavailable or disabled"
        )
        return []
    image = render(path, page.page_number - 1)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    pixels = buf.getvalue()
    process = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", ctx.settings.ocr_language, "tsv"],
        input=pixels,
        capture_output=True,
        timeout=35,
        check=True,
    )
    groups = {}
    for row in csv.DictReader(io.StringIO(process.stdout.decode()), delimiter="\t"):
        if row["level"] == "5" and row["text"].strip():
            key = tuple(row[key] for key in ("block_num", "par_num", "line_num"))
            groups.setdefault(key, []).append(row)
    artifact = f"recortes/{f.file_id}-p{page.page_number}.png" if ctx.output else None
    if artifact:
        atom(ctx.output / artifact, pixels)
    fx, fy = page.width / image.width, page.height / image.height
    extracted = []
    for rows in groups.values():
        left = min(int(row["left"]) for row in rows)
        top = min(int(row["top"]) for row in rows)
        right = max(int(row["left"]) + int(row["width"]) for row in rows)
        bottom = max(int(row["top"]) + int(row["height"]) for row in rows)
        loc = PdfLocation(
            page=page.page_number, bbox=(left * fx, top * fy, right * fx, bottom * fy)
        )
        text = " ".join(row["text"] for row in rows)
        extracted.append(
            item(
                ctx,
                f,
                loc,
                text,
                "Tesseract TSV",
                ["OCR numeric transcription unconfirmed"],
                artifact,
                digest(pixels) if artifact else None,
            )
        )
    if not extracted:
        ctx.manifest.issues.append(f"{f.path} p.{page.page_number}: OCR produced no lines")
    return extracted


def page_regions(page, lines):
    midpoint = page.width / 2
    width = page.width
    left = sum(line["x0"] < width * 0.28 and line["x1"] < midpoint + 16 for line in lines)
    right = sum(line["x0"] > midpoint - 20 and line["x1"] > width * 0.69 for line in lines)
    # Full-width extraction can merge physically separate lines. Use glyph density in the gutter.
    chars = [c for c in page.chars if str(c["text"]).strip()]
    gutter = [c for c in chars if midpoint - 3 < (c["x0"] + c["x1"]) / 2 < midpoint + 3]
    left_glyphs = sum(c["x1"] < midpoint - 5 for c in chars)
    right_glyphs = sum(c["x0"] > midpoint + 5 for c in chars)
    double = (left >= 7 and right >= 7) or (
        min(left_glyphs, right_glyphs) > 300 and len(gutter) < len(chars) * 0.007
    )
    if double:
        columns = (
            page.crop((0, 0, midpoint, page.height)),
            page.crop((midpoint, 0, width, page.height)),
        )
        return [
            column.extract_text_lines(return_chars=False) for column in columns
        ], "PDF text, split columns"
    return [lines], "PDF text, physical lines"


def crosses_crop_edge(line, midpoint, crossing_glyphs):
    """A cropped line ending at the gutter can be part of a full-width passage."""
    x0, top, x1, bottom = (line[key] for key in ("x0", "top", "x1", "bottom"))
    return min(abs(x0 - midpoint), abs(x1 - midpoint)) < 3 and any(
        glyph["top"] < bottom and glyph["bottom"] > top for glyph in crossing_glyphs
    )


def prose_fragments(ctx, f, localized):
    result = []
    pending = []

    def flush():
        if len(pending) < 2:
            pending.clear()
            return
        boxes = [line.location.bbox for line in pending]
        bbox = (
            min(box[0] for box in boxes),
            min(box[1] for box in boxes),
            max(box[2] for box in boxes),
            max(box[3] for box in boxes),
        )
        location = pending[0].location.model_copy(update={"bbox": bbox})
        content = " ".join(line.content for line in pending)
        result.append(item(ctx, f, location, content, "PDF consecutive lines within one column"))
        pending.clear()

    for line in localized:
        current = line.location
        if (
            line.limitations
            or current.figure
            or not line.content
            or len(line.content) < 16
            or ((heading := SECTION.fullmatch(line.content)) and not heading[2])
        ):
            flush()
            continue
        if pending:
            previous = pending[-1]
            earlier = previous.location
            gap = current.bbox[1] - earlier.bbox[3]
            if (
                current.section != earlier.section
                or abs(current.bbox[0] - earlier.bbox[0]) > 25
                or not -1 <= gap <= 9
                or previous.content.endswith((".", "?", "!", ":"))
            ):
                flush()
            elif len(pending) >= 4:
                overlap = pending[-1]
                flush()
                pending.append(overlap)
        pending.append(line)
    flush()
    return result


def read_pdf(ctx, f, path):
    import pdfplumber

    out = []
    section = None
    with pdfplumber.open(path) as document:
        count = len(document.pages)
        if count > ctx.settings.max_pages:
            ctx.manifest.issues.append(
                f"{f.path}: page budget covers {ctx.settings.max_pages}/{count}"
            )
        for page in document.pages[: ctx.settings.max_pages]:
            try:
                lines = page.extract_text_lines(return_chars=False)
                header = [
                    line["text"].strip() for line in lines if line["top"] < page.height * 0.42
                ]
                secondary_heading = any(SECONDARY_TITLE.search(s) for s in header[:7])
                if page.page_number == 1:
                    metadata_title = str(document.metadata.get("Title") or "").strip()
                    if SECONDARY_TITLE.search(metadata_title) or secondary_heading:
                        return [], "Document title or metadata identifies secondary material"
                elif secondary_heading:
                    ctx.manifest.issues.append(
                        f"{f.path} p.{page.page_number}: excluded editorial correction or comment page"
                    )
                    continue
                if page.width * page.height > 4_000_000:
                    ctx.manifest.issues.append(
                        f"{f.path} p.{page.page_number}: page dimensions exceed budget"
                    )
                    continue
                if sum(len(line["text"].strip()) for line in lines) < 90:
                    extracted = ocr_page(ctx, f, path, page)
                    if page.page_number == 1 and any(
                        SECONDARY_TITLE.search(e.content) for e in extracted[:9]
                    ):
                        return [], "OCR title identifies secondary material"
                    out.extend(extracted)
                    continue
                # Tables are separate and numeric cells are never interchangeable with prose.
                n_edges = len(page.edges)
                tables = page.find_tables()[:15] if 12 <= n_edges <= 240 else []
                if n_edges > 240:
                    ctx.manifest.issues.append(
                        f"{f.path} p.{page.page_number}: automatic table geometry exceeded edge budget"
                    )
                regions, method = page_regions(page, lines)
                midpoint = page.width / 2
                crossing_glyphs = (
                    [
                        char
                        for char in page.chars
                        if char["x0"] < midpoint < char["x1"] and char["text"].strip()
                    ]
                    if len(regions) > 1
                    else []
                )
                page_number_matches = [
                    line["text"].strip()
                    for line in lines
                    if (line["top"] < 32 or line["bottom"] > page.height - 32)
                    and re.fullmatch(r"[1-9]\d{0,4}", line["text"].strip())
                ]
                printed = page_number_matches[0] if len(page_number_matches) == 1 else None
                for region in regions:
                    localized = []
                    for line in region:
                        value = line["text"].strip()
                        match = SECTION.match(value)
                        if match and (not match[2] or ":" in value[:22]):
                            section = match[1].lower()
                        caption = CAPTION.match(value)
                        bbox = tuple(round(line[k], 3) for k in ("x0", "top", "x1", "bottom"))
                        limitations = []
                        if crossing_glyphs and crosses_crop_edge(line, midpoint, crossing_glyphs):
                            limitations.append("Column crop intersects a full-width text line")
                        if (
                            "\ufffd" in value
                            or "(cid:" in value
                            or re.search(r"\d\s+\.\s*\d", value)
                        ):
                            limitations.append("Ambiguous PDF glyphs or decimal transcription")
                        if re.search(r"\s{5,}", value) or any(
                            table.bbox[0] <= bbox[0]
                            and table.bbox[1] <= bbox[1]
                            and table.bbox[2] >= bbox[2]
                            and table.bbox[3] >= bbox[3]
                            for table in tables
                        ):
                            limitations.append("Tabular layout; prose parsing is disabled")
                        localized.append(
                            item(
                                ctx,
                                f,
                                PdfLocation(
                                    page=page.page_number,
                                    bbox=bbox,
                                    section=section,
                                    printed_page=printed,
                                    figure=caption[1] if caption else None,
                                ),
                                value,
                                method,
                                limitations,
                            )
                        )
                    out.extend(localized)
                    out.extend(prose_fragments(ctx, f, localized))
                for index, table in enumerate(tables, 1):
                    out.append(
                        item(
                            ctx,
                            f,
                            PdfLocation(
                                page=page.page_number,
                                bbox=table.bbox,
                                section=section,
                                printed_page=printed,
                                table=index,
                            ),
                            "\n".join(
                                " | ".join(cell or "" for cell in row) for row in table.extract()
                            )[:12000],
                            "pdfplumber detected table",
                            ["Verify cell geometry before quantitative use"],
                        )
                    )
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                ctx.manifest.issues.append(f"{f.path} p.{page.page_number}: {type(error).__name__}")
            finally:
                page.close()
    return out, None


def table_frame(rows):
    header, *data = rows
    names = [str(value).strip() if value is not None else "" for value in header]
    if not names or not all(names) or len(set(names)) != len(names):
        raise ValueError("missing or duplicate column headers")
    if any(len(row) != len(names) for row in data):
        raise ValueError("data and header widths differ")
    return pd.DataFrame.from_records(data, columns=names)


def csv_data(ctx, f, path):
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter=delimiter, strict=True)
        header = next(reader)
        last = reader.line_num
        rows = [header]
        positions = []
        while len(rows) <= ctx.settings.max_table_rows:
            start = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            rows.append(row)
            positions.append((start, reader.line_num))
        else:
            if next(reader, None) is not None:
                raise ValueError("table exceeds complete-analysis row budget")
        frame = table_frame(rows)
        location = LineLocation(
            kind="csv", start=1, end=reader.line_num, header_lines=(1, last), records=(1, len(rows))
        )
        asset = item(
            ctx,
            f,
            location,
            f"{len(frame)} data records; columns: {', '.join(frame.columns)}",
            "CSV logical records; physical line ranges",
        )
        evidence = [asset]
        if len(frame) <= 100:
            for index, bounds in enumerate(positions, 2):
                data = repr(dict(zip(header, rows[index - 1], strict=True)))
                evidence.append(
                    item(
                        ctx,
                        f,
                        LineLocation(
                            kind="csv",
                            start=bounds[0],
                            end=bounds[1],
                            records=(index, index),
                            header_lines=(1, last),
                        ),
                        data,
                        "CSV row",
                    )
                )
        return evidence, [DataAsset(asset, frame, f)]


def xlsx_rows(path, max_bytes):
    import openpyxl

    with zipfile.ZipFile(path) as zipped:
        if sum(info.file_size for info in zipped.infolist()) > max_bytes:
            raise ValueError("XLSX expanded XML exceeds byte budget")
    original = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        for sheet in original:
            yield sheet.title, sheet.iter_rows(values_only=True), "openpyxl"
    finally:
        original.close()


def xls_rows(path):
    import xlrd

    book = xlrd.open_workbook(path, on_demand=True)
    try:
        for sheet in book.sheets():
            yield (
                sheet.name,
                (tuple(cell.value for cell in row) for row in sheet.get_rows()),
                "xlrd",
            )
    finally:
        book.release_resources()


def excel_data(ctx, f, path):
    from openpyxl.utils import get_column_letter

    evidence = []
    assets = []
    is_xlsx = path.suffix.lower() == ".xlsx"
    for name, rows, method in (
        xlsx_rows(path, ctx.settings.max_total_bytes) if is_xlsx else xls_rows(path)
    ):
        collected = []
        warning = []
        formulas = False
        width = 0
        ended = 0
        for index, cells in enumerate(rows, 1):
            ended = index
            if index > ctx.settings.max_table_rows or len(cells) > 2000:
                warning.append("Sheet exceeds full-range analysis budget")
                break
            values = [value if value != "" else None for value in cells]
            formulas |= is_xlsx and any(
                isinstance(value, str) and value.startswith("=") for value in cells
            )
            while values and values[-1] is None:
                values.pop()
            width = max(width, len(values))
            collected.append(values)
        if not width:
            continue
        header_index = next(
            (
                i
                for i, row in enumerate(collected[:15])
                if len(row) == width
                and all(isinstance(v, str) and v.strip() for v in row)
                and len(set(row)) == len(row)
            ),
            None,
        )
        if header_index is None or any(len(row) != width for row in collected[header_index + 1 :]):
            warning.append("Header, merged cells, or ragged rows require contextual mapping")
        if formulas:
            warning.append(
                "Formula cells detected; formula and cached result may differ; no recalculation"
            )
        if not is_xlsx:
            warning.append("Legacy Excel exposes stored cell content; formula lineage unavailable")
        columns = collected[header_index] if header_index is not None else []
        last_row = len(collected)
        region = f"A1:{get_column_letter(width)}{last_row}"
        loc = SheetLocation(
            sheet=name,
            cells=region,
            header_row=header_index + 1 if header_index is not None else None,
        )
        asset = item(
            ctx,
            f,
            loc,
            f"{last_row} inspected rows; columns: {', '.join(columns)}",
            f"{method} sheet range; {ended} rows visited",
            warning,
        )
        evidence.append(asset)
        if not warning and header_index is not None:
            frame = table_frame(collected[header_index:])
            assets.append(DataAsset(asset, frame, f))
            if len(frame) * len(columns) <= 300:
                for index, row in enumerate(collected[header_index + 1 :], header_index + 2):
                    evidence.append(
                        item(
                            ctx,
                            f,
                            SheetLocation(
                                sheet=name,
                                cells=f"A{index}:{get_column_letter(width)}{index}",
                                header_row=header_index + 1,
                            ),
                            repr(dict(zip(columns, row, strict=True))),
                            f"{method} row",
                        )
                    )
    return evidence, assets


def r_data(ctx, f, path):
    import pyreadr

    assets = []
    method = "pyreadr"
    try:
        frames = pyreadr.read_r(str(path))
    except (OSError, ValueError, pyreadr.LibrdataError):
        if not ctx.settings.r_image:
            raise
        frames = {}
    if not frames and ctx.settings.r_image:
        from .r_adapter import decode

        frames, image = decode(path, ctx)
        method = f"isolated R adapter ({image}); flat atomic data frames or matrices"
    for name, frame in frames.items():
        if len(frame) > ctx.settings.max_table_rows:
            ctx.manifest.issues.append(f"{f.path}: R object exceeds row budget")
            continue
        columns = list(map(str, frame.columns))
        loc = ObjectLocation(name=name or "(unnamed)", rows=len(frame), variables=columns)
        asset = item(ctx, f, loc, f"{len(frame)} rows; columns: {', '.join(columns)}", method)
        assets.append(DataAsset(asset, frame.set_axis(columns, axis=1), f))
    if not assets:
        raise ValueError("No supported R data frames; lists/S4 require isolated R decoding")
    return [asset.evidence for asset in assets], assets


def ingest(ctx):
    evidence = []
    tables = {}
    for f in ctx.manifest.files:
        if not f.allowed:
            continue
        path = inside(ctx.root, f.path)
        try:
            entries = []
            assets = []
            if file_digest(path) != f.sha256:
                raise ValueError("source changed after inventory")
            if f.kind == "pdf":
                entries, secondary = read_pdf(ctx, f, path)
                if secondary:
                    f.allowed, f.state, f.reason = False, "excluded", secondary
                    continue
            elif f.kind in {"text", "code"}:
                entries = numbered_text(ctx, f, path)
            elif path.suffix.lower() in {".csv", ".tsv"}:
                entries, assets = csv_data(ctx, f, path)
            elif path.suffix.lower() in {".xls", ".xlsx"}:
                entries, assets = excel_data(ctx, f, path)
            elif path.suffix.lower() in {".rds", ".rda", ".rdata"}:
                entries, assets = r_data(ctx, f, path)
            elif f.kind == "figure":
                from PIL import Image

                with Image.open(path) as image:
                    entries = [
                        item(
                            ctx,
                            f,
                            FigureLocation(region=(0, 0, *image.size)),
                            f"{image.format} image: {image.width} × {image.height}",
                            "Pillow metadata",
                            ["Pixels do not recover underlying observations"],
                        )
                    ]
            else:
                f.state = "inventory"
                continue
            if f.sha256 != file_digest(path):
                raise ValueError("source changed during extraction")
            evidence.extend(entries)
            tables.update({asset.evidence.evidence_id: asset for asset in assets})
            f.state = "read" if entries else "failed"
            if not entries:
                f.reason = "No usable content extracted"
        except Exception as error:
            f.state, f.reason = (
                "failed",
                f"{type(error).__name__}: reader could not extract a complete source",
            )
            ctx.manifest.issues.append(f"{f.path}: {f.reason}")
    return evidence, tables
