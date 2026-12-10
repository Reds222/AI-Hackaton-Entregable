import re
from collections import Counter
from pathlib import PurePosixPath

from .binding import (
    FIXED,
    INCLUSION,
    METHODS,
    METHOD_TERMS,
    NO_MISSING,
    RAW,
    column_defines_outcome,
    column_outcomes,
    file_matches,
    independent_unit,
    normalized,
    outcome_key,
    population_matches,
    published_measurement,
    recorded_units,
    resolve_binding,
    scope_for,
    word_literal,
)
from .contracts import (
    Abstention,
    Binding,
    CheckPlan,
    Claim,
    Limitation,
    PdfLocation,
    PlanProof,
    Scope,
)
from .science import NUMERIC, rounding_tolerance
from .storage import identifier

COUNT = r"(?<![\w.,+−^-])(?:[1-9]\d{0,2}(?:,\d{3})+|\d+)(?![\w.,+−^-])"
RATIOS = [
    re.compile(
        rf"(?P<n>{COUNT})\s*(?:/|out of|of)\s*(?P<d>{COUNT})"
        rf"\s+(?:[A-Za-z][\w-]*\s+){{0,3}}\(\s*(?P<p>{NUMERIC})\s*%\s*\)",
        re.I,
    ),
    re.compile(
        rf"(?P<p>{NUMERIC})\s*%\s*\(\s*(?P<n>{COUNT})\s*(?:/|out of|of)"
        rf"\s*(?P<d>{COUNT})\b(?:\s+[A-Za-z][\w-]*){{0,4}}\s*\)",
        re.I,
    ),
    re.compile(rf"(?P<n>{COUNT})\s*/\s*(?P<d>{COUNT})\s*\(\s*(?P<p>{NUMERIC})\s*%\s*\)", re.I),
]
HEDGE = re.compile(r"approx|about|nearly|almost|roughly|around|cerca|aproxim|estimated", re.I)
VERB = re.compile(
    r"\b(found|observed|show(?:s|ed)?|report(?:ed|s)?|associated|increased|decreased|"
    r"higher|lower|predict(?:ed|s)?|identified|demonstrat\w*|mean|median|achieved|"
    r"argue|suggest\w*|conclude\w*|was|were|se observó|encontramos|fue|fueron|mostr\w*)\b",
    re.I,
)
SOURCE = re.compile(
    r"^(?:In|For) (?P<population>[^,;]+), the (?P<method>mean|median|sample SD|count|"
    r"share|Wilson lower|Wilson upper|OLS coefficient|Welch p|BH adjusted p|score AUC|"
    r"aggregate share) of (?P<field>[\w.-]+)(?: with (?P<other>[\w.+-]+))?"
    r"(?: for (?P<comparison>[\w.:-]+))? was (?P<value>" + NUMERIC + r") (?P<unit>[\w%/().^-]+)"
    r" from (?P<file>[\w./ -]+?)(?: sheet (?P<sheet>[^;]+))?; "
    r"(?P<rows>\d+) (?:raw independent rows by (?P<id>[\w.-]+)|aggregate rows);"
    r" all rows, no missing values\.?$",
    re.I,
)
PRIMARY_SECTIONS = {"abstract", "results", "result", "findings", "conclusions", "conclusion"}
STOP_SECTIONS = {"references", "bibliography", "acknowledgments", "acknowledgements"}


def make_claim(manifest, source, text, **kwargs):
    return Claim(
        claim_id=identifier("c", [manifest.paper_id, source.evidence_id, text]),
        text=text,
        source_id=source.evidence_id,
        **kwargs,
    )


def make_plan(claim, method, scope, inputs, **kwargs):
    return CheckPlan(
        plan_id=identifier("check", [claim.claim_id, method, inputs]),
        claim_id=claim.claim_id,
        method=method,
        scope=scope,
        input_ids=inputs,
        **kwargs,
    )


def anchored_ratio(text):
    matches = [
        m
        for pattern in RATIOS
        for m in pattern.finditer(text)
        if not re.search(r"(?:[+−^-]|\d\s*[eE])\s*$", text[: m.start("n")])
    ]
    unique = {(m.start(), m.end(), *m.groupdict().values()): m for m in matches}
    # A claim with several numeric comparisons needs independent contextual anchors.
    if len(unique) != 1 or text.count("%") != 1 or HEDGE.search(text):
        return None
    match = next(iter(unique.values()))
    return tuple(int(match[name].replace(",", "")) for name in ("n", "d")) + (match["p"],)


def scientific_sources(manifest, evidence):
    allowed = {
        f.file_id
        for f in manifest.files
        if f.allowed and f.state == "read" and f.kind in {"pdf", "text", "table"}
    }
    return [
        e
        for e in evidence
        if e.file_id in allowed
        and e.location.kind not in {"code", "artifact"}
        and getattr(e.location, "section", None) not in STOP_SECTIONS
    ]


def blocked(claim, source, method, cause, detail, ids=()):
    inputs = list(dict.fromkeys([source.evidence_id, *ids]))
    return make_plan(
        claim,
        method,
        scope_for(method),
        inputs,
        missing=[detail],
        abstention=cause,
        limitations=[Limitation(cause=cause, detail=detail, evidence_ids=inputs)],
    )


def proof_candidates(
    sources, asset, claim, method, field, unit_id, rows, other=None, contrast=None
):
    path = asset.file.path
    sheet = getattr(asset.evidence.location, "sheet", None)
    source_files = {e.file_id for e in sources if file_matches(path, sheet, e.content)}
    scoped = [e for e in sources if e.file_id in source_files or e.evidence_id == claim.source_id]
    result = published_measurement(claim.text)
    outcome = result["outcome"] if result else field

    def cited(role, items, rule):
        return [
            PlanProof(requirement=role, evidence_id=e.evidence_id, quote=e.content)
            for e in items
            if not e.limitations and rule(e.content)
        ]

    proof = []
    proof += cited("dataset", scoped, lambda q: file_matches(path, sheet, q))
    proof += cited(
        "population",
        scoped,
        lambda q: file_matches(path, sheet, q)
        and population_matches((result or {}).get("population") or claim.population, q),
    )
    proof += cited("method", scoped, lambda q: re.search(METHOD_TERMS[method], q, re.I))
    proof += cited(
        "outcome",
        scoped,
        lambda q: bool(column_outcomes(field, q)),
    )
    proof += cited(
        "units",
        [*scoped, asset.evidence],
        lambda q: recorded_units(field, outcome, q, outcome_key(field) == outcome_key(outcome))
        or (method == "ols" and contrast and recorded_units(contrast, contrast, q, True)),
    )
    proof += cited("analysis_unit", scoped, lambda q: unit_id and independent_unit(unit_id, q))
    proof += cited(
        "rows",
        [*scoped, asset.evidence],
        lambda q: re.search(
            rf"(?<![\d.]){rows}\s+(?:(?:raw|eligible|aggregate|independent|data|complete)\s+)*(?:rows|records|observations|cases|measurements|participants)\b",
            q,
            re.I,
        ),
    )
    proof += cited("inclusion", scoped, lambda q: re.search(INCLUSION, q, re.I))
    proof += cited("missing", scoped, lambda q: re.search(NO_MISSING, q, re.I))
    proof += cited(
        "provenance", scoped, lambda q: re.search(FIXED if method == "auc" else RAW, q, re.I)
    )
    columns = (other or "").split("+") if method == "ols" else [other]
    proof += cited("predictors", scoped, lambda q: any(word_literal(col, q) for col in columns))
    levels = (contrast or "").split(":") if method == "welch" else [contrast]
    proof += cited("contrast", scoped, lambda q: any(word_literal(level, q) for level in levels))
    return list({(p.requirement, p.evidence_id, p.quote): p for p in proof}.values())


def quantitative_plan(claim, source, assets, match, lookup=None):
    lookup = lookup or {source.evidence_id: source}
    method = METHODS.get(match["method"].lower(), match["method"].lower())
    file_name = match["file"]
    exact = [
        asset
        for asset in assets.values()
        if (
            asset.file.path == file_name
            or ("/" not in file_name and PurePosixPath(asset.file.path).name == file_name)
        )
        and getattr(asset.evidence.location, "sheet", None) == match["sheet"]
    ]
    if len(exact) != 1:
        return blocked(
            claim,
            source,
            method,
            Abstention.MISSING if not exact else Abstention.AMBIGUOUS,
            "No unique complete table matches the published path and sheet.",
        )
    asset = exact[0]
    proof = proof_candidates(
        list(lookup.values()),
        asset,
        claim,
        method,
        match["field"],
        match["id"],
        int(match["rows"]),
        match["other"],
        match["comparison"],
    )
    suggestion = Binding(
        claim_id=claim.claim_id,
        table_id=asset.evidence.evidence_id,
        method=method,
        published=match["value"],
        population=match["population"],
        unit=match["unit"],
        field=match["field"],
        other=match["other"],
        comparison=match["comparison"],
        identifier=match["id"],
        rows=int(match["rows"]),
        outcome=match["field"],
        proof=proof,
    )
    return model_plan(claim, suggestion, lookup, assets, set(lookup))


def documented_plan(claim, source, assets, lookup):
    result = published_measurement(claim.text)
    if not result or result["method"] not in {"mean", "median", "sample_sd"}:
        return None
    matches = []
    sources = list(lookup.values())
    for asset in assets.values():
        path = asset.file.path
        sheet = getattr(asset.evidence.location, "sheet", None)
        table_sources = {e.file_id for e in sources if file_matches(path, sheet, e.content)}
        if not any(
            file_matches(path, sheet, e.content)
            and population_matches(result["population"], e.content)
            for e in sources
            if e.file_id in table_sources
        ):
            continue
        scoped = [e.content for e in sources if e.file_id in table_sources and not e.limitations]
        fields = [
            field
            for field in asset.frame.columns
            if outcome_key(field) == outcome_key(result["outcome"])
            or any(column_defines_outcome(field, result["outcome"], text) for text in scoped)
        ]
        units = [
            field
            for field in asset.frame.columns
            if any(independent_unit(field, text) for text in scoped)
        ]
        if len(fields) > 1 or len(units) > 1:
            return blocked(
                claim,
                source,
                result["method"],
                Abstention.AMBIGUOUS,
                "The linked table offers several outcome columns or independent-unit identifiers.",
                [asset.evidence.evidence_id],
            )
        if not fields:
            return blocked(
                claim,
                source,
                result["method"],
                Abstention.AMBIGUOUS,
                f"No column in the population-linked table is documented as {result['outcome']}.",
                [asset.evidence.evidence_id],
            )
        unit_id = units[0] if units else None
        proof = proof_candidates(
            sources, asset, claim, result["method"], fields[0], unit_id, len(asset.frame)
        )
        matches.append(
            Binding(
                claim_id=claim.claim_id,
                table_id=asset.evidence.evidence_id,
                method=result["method"],
                published=result["value"],
                population=result["population"],
                unit=result["unit"],
                field=fields[0],
                other=None,
                comparison=None,
                identifier=unit_id,
                rows=len(asset.frame),
                outcome=result["outcome"],
                proof=proof,
            )
        )
    if len(matches) == 1:
        return model_plan(claim, matches[0], lookup, assets, set(lookup))
    if len(matches) > 1:
        return blocked(
            claim,
            source,
            result["method"],
            Abstention.AMBIGUOUS,
            "Several complete tables are linked to this population and outcome.",
            [candidate.table_id for candidate in matches],
        )
    if assets and any(
        file_matches(asset.file.path, getattr(asset.evidence.location, "sheet", None), e.content)
        for asset in assets.values()
        for e in sources
    ):
        return blocked(
            claim,
            source,
            result["method"],
            Abstention.AMBIGUOUS,
            "The available dataset is not explicitly linked to the published population.",
        )
    return None


def plans_for(claim, source, assets, manifest, lookup=None):
    text = claim.text.strip()
    binding = SOURCE.fullmatch(text)
    if binding:
        return [quantitative_plan(claim, source, assets, binding, lookup)]
    if lookup and (documented := documented_plan(claim, source, assets, lookup)):
        return [documented]
    operands = anchored_ratio(text)
    cause = Abstention.EXTRACTION if source.limitations else Abstention.MISSING
    detail = "The available material did not establish an outcome-matched executable analysis."
    if source.limitations:
        detail = "; ".join(source.limitations)
    elif not operands and re.search(
        r"[+−-]?\d+(?:[.eE]\d+)?\s*/\s*[+−-]?\d+(?:[.eE]\d+)?\s*\([^)]*%\)", text
    ):
        cause = Abstention.UNSUPPORTED
        detail = (
            "This ratio could not be parsed as one unambiguous pair of nonnegative integer counts."
        )
    elif re.search(
        r"\b(?:Cox regression|mixed-effects model|qualitative thematic analysis|hazard ratio)\b",
        text,
        re.I,
    ):
        cause = Abstention.UNSUPPORTED
        detail = "The stated method is not implemented by the scientific executor."
    unknown = blocked(claim, source, "scientific_assessment", cause, detail)
    if not operands:
        return [unknown]
    n, d, p = operands
    subclaim = make_claim(
        manifest,
        source,
        text,
        importance="supporting",
        parent_id=claim.claim_id,
        population=claim.population,
        outcome="Arithmetic of the reported percentage",
        unit="%",
    )
    # Parent and child share source wording, but have different identities and scopes.
    subclaim.claim_id = identifier("c", [claim.claim_id, "arithmetic"])
    ratio_plan = make_plan(
        subclaim,
        "ratio",
        Scope.INTERNAL,
        [source.evidence_id],
        parameters={"numerator": n, "denominator": d},
        published=p,
        tolerance=rounding_tolerance(p),
        missing=source.limitations,
        abstention=Abstention.EXTRACTION if source.limitations else None,
        assumptions=[
            "Counts and percent appear in the same syntactic expression",
            "Compare with conventional rounding at the reported precision",
        ],
        context={"unit": "%", "comparison": claim.text},
    )
    return [unknown, (subclaim, ratio_plan)]


def candidates(manifest, evidence):
    primary = {f.file_id for f in manifest.files if f.path == manifest.primary and f.allowed}
    text = []
    section = None
    for source in evidence:
        if source.file_id not in primary:
            continue
        content = source.content.strip()
        heading = re.match(
            r"^#{0,6}\s*(Abstract|Results?|Conclusions?|Findings|Methods|References)\s*$",
            content,
            re.I,
        )
        if heading:
            section = heading[1].lower()
            continue
        location = source.location
        label = location.section if isinstance(location, PdfLocation) else section
        if label in STOP_SECTIONS or (isinstance(location, PdfLocation) and location.table):
            continue
        text.append((source, label))
    return text


def offline_claims(manifest, evidence):
    output = []
    seen = set()
    text_candidates = candidates(manifest, evidence)
    has_sections = any(label in PRIMARY_SECTIONS for _, label in text_candidates)
    for source, label in text_candidates:
        content = re.sub(r"^#{1,6}\s+|^[-*]\s+", "", source.content.strip())
        binding = SOURCE.fullmatch(content)
        # Source excerpts can contain more than one sentence, but each reported comparison is separate.
        excerpts = [content] if binding else re.split(r"(?<=[.!?])\s+(?=[A-Z])", content)
        for quote in excerpts:
            ratio = anchored_ratio(quote)
            measurement = published_measurement(quote)
            if not (
                binding or ratio or measurement or (len(quote.split()) >= 6 and VERB.search(quote))
            ):
                continue
            if not (
                binding or ratio or measurement or label in PRIMARY_SECTIONS or not has_sections
            ):
                continue
            if source.limitations and any("Tabular layout" in note for note in source.limitations):
                continue
            if quote in seen:
                continue
            seen.add(quote)
            population = binding["population"] if binding else (measurement or {}).get("population")
            outcome = binding["field"] if binding else (measurement or {}).get("outcome")
            unit = binding["unit"] if binding else (measurement or {}).get("unit")
            output.append(
                make_claim(
                    manifest,
                    source,
                    quote,
                    population=population,
                    outcome=outcome,
                    unit=unit,
                    importance="central" if label == "abstract" else "supporting",
                )
            )
    return output


def add_profiles(plans, assets):
    for key, asset in assets.items():
        plans.append(
            CheckPlan(
                plan_id=identifier("profile", key),
                claim_id="data-profile",
                method="profile",
                scope=Scope.INTERNAL,
                input_ids=[key],
                context={"table": asset.file.path},
                assumptions=[
                    "All rows in the cited range; counts do not establish scientific validity"
                ],
            )
        )


def count_verdicts(findings):
    return dict(Counter(finding.verdict.value for finding in findings))


def model_plan(claim, suggestion, lookup, assets, approved_source_ids):
    asset = assets.get(suggestion.table_id)
    if not asset or claim.source_id not in lookup:
        return None
    authorized = {key: value for key, value in lookup.items() if key in approved_source_ids}
    source = lookup[claim.source_id]
    path = asset.file.path
    sheet = getattr(asset.evidence.location, "sheet", None)
    issues, unit_data, proof = resolve_binding(
        claim, suggestion, authorized, asset.evidence, path, sheet
    )
    scope = scope_for(suggestion.method)
    ids = list(
        dict.fromkeys(
            [claim.source_id, asset.evidence.evidence_id, *(p.evidence_id for p in proof)]
        )
    )

    def issue(detail, cause):
        issues.append(Limitation(cause=cause, detail=detail, evidence_ids=ids))

    if scope == Scope.REPRODUCTION and (
        asset.file.data_class in {"aggregate", "transcribed"}
        or "result-like filename" in asset.file.provenance
    ):
        issue(
            "File provenance indicates published or aggregated results; raw reproduction is unsupported.",
            Abstention.MISSING,
        )
    same_name = [
        item
        for item in assets.values()
        if PurePosixPath(item.file.path).name.casefold() == PurePosixPath(path).name.casefold()
        and getattr(item.evidence.location, "sheet", None) == sheet
    ]
    if len(same_name) > 1 and not any(
        anchor.requirement == "dataset" and word_literal(path, anchor.quote)
        for anchor in proof
        if "/" in path
    ):
        issue(
            "Several supplied files share the cited basename and sheet; cite the exact path.",
            Abstention.AMBIGUOUS,
        )
    mixed_groups = [
        column
        for column in asset.frame.columns
        if normalized(column) in {"group", "cohort", "population", "study group", "cohort id"}
        and asset.frame[column].nunique(dropna=True) > 1
    ]
    if mixed_groups and not any(
        anchor.requirement == "population"
        and re.search(
            r"\b(?:pooled across|all .{0,60} combined|pooled sample)\b", anchor.quote, re.I
        )
        for anchor in proof
    ):
        issue(
            "The complete table has multiple group labels; the cited population requires a documented pooled analysis or a filtered input.",
            Abstention.AMBIGUOUS,
        )
    fields = [suggestion.field, suggestion.identifier]
    if suggestion.method in {"auc", "aggregate_share", "welch", "ols"}:
        fields.extend(
            (suggestion.other or "").split("+")
            if suggestion.method == "ols"
            else [suggestion.other]
        )
    if any(field is not None and field not in asset.frame.columns for field in fields):
        issue(
            "The proposed column identifiers do not match the exact table headers.",
            Abstention.AMBIGUOUS,
        )
    if len(asset.frame) != suggestion.rows:
        issue(
            "The complete table does not have the supported analysis row count.",
            Abstention.AMBIGUOUS,
        )
    if source.limitations:
        issue("The published result has unresolved extraction limitations.", Abstention.EXTRACTION)
    if not re.fullmatch(NUMERIC, suggestion.published):
        issue("The published value is not an interpretable decimal.", Abstention.AMBIGUOUS)
    payload = suggestion.model_dump(mode="json", exclude={"method_id", "method_quote"})
    payload["proof"] = [p.model_dump(mode="json") for p in proof]
    published = suggestion.published if re.fullmatch(NUMERIC, suggestion.published) else None
    return make_plan(
        claim,
        suggestion.method,
        scope,
        ids,
        parameters={
            "field": suggestion.field,
            "other": suggestion.other,
            "comparison": suggestion.comparison,
            "rows": suggestion.rows,
            "identifier": suggestion.identifier,
            "table_id": suggestion.table_id,
            "binding": payload,
            "table_path": path,
            "sheet": sheet,
        },
        assumptions=[
            "Uses the cited method on the complete table with no filtering or imputation."
        ],
        missing=list(dict.fromkeys(item.detail for item in issues)),
        abstention=issues[0].cause if issues else None,
        limitations=issues,
        context={
            "population": suggestion.population,
            "outcome": suggestion.outcome
            or (published_measurement(claim.text) or {}).get("outcome", ""),
            "unit": suggestion.unit,
            "unit_of_analysis": suggestion.identifier or "aggregate row",
            "design": suggestion.method,
            "filters": "all rows",
            "missing_values": "reject",
            **unit_data,
        },
        published=published,
        tolerance=rounding_tolerance(published) if published is not None else None,
    )
