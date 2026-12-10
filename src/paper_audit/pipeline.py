import csv
import importlib.metadata
import io
import json
import platform
import re
import resource
import subprocess
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter, process_time
from uuid import uuid4

from .binding import published_measurement
from .contracts import (
    Abstention,
    ArtifactLocation,
    CheckPlan,
    CollectionSummary,
    EvidenceItem,
    Limitation,
    Recommendation,
    ReviewDossier,
    RunMetrics,
    Scope,
    SourceQuote,
    Verdict,
)
from .inputs import discover, inventory
from .planning import (
    add_profiles,
    anchored_ratio,
    candidates,
    count_verdicts,
    make_claim,
    model_plan,
    offline_claims,
    plans_for,
    scientific_sources,
)
from .gemini import GeminiProvider
from .provider import (
    ContextAssessment,
    OpenAIProvider,
    consolidate,
    cost,
    extract,
    prompt_versions,
    propose,
    summarize_usage,
    vision_diagnostics,
)
from .readers import ReadContext, ingest
from .reports import save, sqlite_index
from .sandbox import INTERPRETERS, execute_code
from .science import execute
from .storage import atom, derived, file_digest, identifier, inside, write_json
from .validation import ResultsArtifact, classify, index, validate_dossier

ENTRY_POINT = re.compile(
    r"^Reproduction entry point: (?P<entry>[^;]+); inputs: (?P<input>.+)$", re.I
)


@contextmanager
def stage(metrics, name):
    start = perf_counter()
    try:
        yield
    finally:
        metrics.stages[name] = perf_counter() - start


def environment():
    package = Path(__file__).parent
    project = package.parent.parent
    entries = {
        str(file.relative_to(package)): file_digest(file)
        for file in package.rglob("*")
        if file.suffix in {".py", ".j2", ".txt", ".R"} and file.is_file()
    }
    output = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "source": identifier("code", entries),
        "prompts": json.dumps(prompt_versions(), sort_keys=True),
    }
    for name in (
        "paper-audit",
        "pdfplumber",
        "pypdfium2",
        "numpy",
        "scipy",
        "scikit-learn",
        "pandas",
        "statsmodels",
        "pyreadr",
        "openpyxl",
        "openai",
    ):
        output[name] = importlib.metadata.version(name)
    lockfile = project / "uv.lock"
    if lockfile.exists():
        output["lockfile_sha256"] = file_digest(lockfile)
    revision = subprocess.run(
        ["git", "-C", str(project), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if revision.returncode == 0:
        output["git"] = revision.stdout.strip()
    return output


def code_plans(plans, manifest, evidence):
    sources = {f.path: f for f in manifest.files if f.allowed and f.state == "read"}
    has_code = [
        f.path
        for f in sources.values()
        if f.kind == "code" and Path(f.path).suffix.lower() in INTERPRETERS
    ]
    if not has_code:
        return
    for source, _ in candidates(manifest, evidence):
        match = ENTRY_POINT.fullmatch(source.content.strip())
        if not match:
            continue
        entry, inputs = match["entry"].strip(), [part.strip() for part in match["input"].split(",")]
        paths = [entry, *inputs]
        if entry not in has_code or any(path not in sources for path in paths):
            continue
        selected = [source.evidence_id]
        for path in paths:
            selected.extend(
                e.evidence_id
                for e in evidence
                if e.file_id == sources[path].file_id
                and (e.location.kind != "csv" or e.location.records[0] == 1)
            )
        plans.append(
            CheckPlan(
                plan_id=identifier("code-check", [entry, selected]),
                claim_id="code-review",
                method="code_execution",
                scope=Scope.CODE,
                input_ids=selected,
                parameters={"entry": entry, "files": inputs},
            )
        )
    if not any(plan.scope == Scope.CODE for plan in plans):
        first = sources[has_code[0]].file_id
        plans.append(
            CheckPlan(
                plan_id=identifier("code-review", first),
                claim_id="code-review",
                method="code_execution",
                scope=Scope.CODE,
                input_ids=[e.evidence_id for e in evidence if e.file_id == first],
                missing=[
                    "Inspected code lacks a supported documented entry point with authorized inputs"
                ],
            )
        )


def local_main_claims(heuristics, candidate_sections, evidence):
    selected = []
    for claim in heuristics:
        text = claim.text.strip()
        source = evidence[claim.source_id]
        if "Column crop intersects a full-width text line" in source.limitations:
            continue
        location = source.location
        early_conclusion = (
            getattr(location, "page", None) == 1
            and candidate_sections.get(claim.source_id) in {"abstract", "conclusion", "conclusions"}
            and re.match(r"^[A-Z]", text)
            and text.endswith(".")
            and re.search(
                r"\b(?:predict(?:s|ed)|detect(?:s|ed)|associate[ds]|"
                r"improv(?:es|ed)|correlate[ds])\b",
                text,
                re.I,
            )
            and not any(len(word) > 30 for word in text.split())
        )
        if (
            published_measurement(text)
            or anchored_ratio(text)
            or early_conclusion
            or (
                candidate_sections.get(claim.source_id)
                in {"abstract", "findings", "conclusion", "conclusions", "results", "result", None}
                and re.match(r"^[A-ZÁÉÍÓÚ]", text)
                and text.endswith((".", "!", "?"))
                and re.search(
                    r"^(?:(?:however,|notably,|overall,|although|in addition,)\s+)?"
                    r"(?:we (?:argue|found|observed|show|conclude|report|identified)|"
                    r"our (?:findings|results)|this (?:study|analysis) (?:found|shows))\b",
                    text,
                    re.I,
                )
            )
        ):
            selected.append(claim)
    return selected


def plan_context(provider, plans, claims, lookup, chunk_chars):
    for plan in plans:
        if plan.missing or plan.published is None:
            continue
        claim = claims[plan.claim_id]
        source = lookup[claim.source_id]
        payload = {
            "evidence_id": source.evidence_id,
            "source": source.content,
            "claim": claim.text,
            "operands": {key: value for key, value in plan.parameters.items() if key != "binding"},
            "published": plan.published,
            "comparison": plan.context,
            "scope": plan.scope.value,
            "evidence": plan.parameters.get("binding", {}).get("proof", []),
        }
        cause = Abstention.API
        if provider.remaining <= 0 or len(json.dumps(payload, ensure_ascii=False)) > chunk_chars:
            detail = "The API call or context budget did not permit checking this comparison before execution."
        else:
            try:
                assessment = provider.ask("context", payload, ContextAssessment, role="reasoning")
                evidence = lookup.get(assessment.evidence_id)
                if (
                    evidence
                    and assessment.evidence_id in plan.input_ids
                    and assessment.quote.strip()
                    and assessment.quote in evidence.content
                ):
                    if assessment.comparable:
                        continue
                    cause = Abstention.AMBIGUOUS
                    detail = "The contextual review found an unresolved comparability issue."
                else:
                    detail = "The contextual review did not provide a valid citation from the submitted plan."
            except ValueError as error:
                detail = f"Contextual API review unavailable: {error}"
        plan.missing.append(detail)
        plan.abstention = cause
        plan.limitations.append(Limitation(cause=cause, detail=detail, evidence_ids=plan.input_ids))


def prioritize_extraction(excerpts, heuristics):
    # Excerpts with a locally checkable claim must fit even in a one-extraction pilot.
    checkable = {
        claim.source_id
        for claim in heuristics
        if anchored_ratio(claim.text) or published_measurement(claim.text)
    }
    priority = {"abstract": 0, "conclusion": 1, "conclusions": 1, "results": 2, "findings": 2}
    return sorted(
        excerpts,
        key=lambda pair: (
            bool(pair[0].limitations),
            pair[0].evidence_id not in checkable,
            priority.get(pair[1], 3),
        ),
    )


def selection(settings, provider, manifest, evidence, assets, diagnostics, inspect):
    coverage = {
        "heuristic_candidates": 0,
        "eligible_fragments": 0,
        "model_reviewed_fragments": 0,
        "model_candidates": 0,
        "model_consolidated_candidates": 0,
        "main_claims": 0,
    }
    if inspect:
        return [], [], [], coverage
    heuristics = offline_claims(manifest, evidence)
    registered = {e.evidence_id: e for e in scientific_sources(manifest, evidence)}
    excerpts = candidates(manifest, evidence)
    coverage["heuristic_candidates"] = len(heuristics)
    coverage["eligible_fragments"] = len(excerpts)
    context_reserve = planning_reserve = 0
    if provider:
        budget = settings.max_model_calls
        context_reserve = min(max(1, budget // 6), max(0, budget - 1))
        planning_reserve = min(max(1, budget // 6), max(0, budget - context_reserve - 1))
        later = context_reserve + planning_reserve
        excerpts = prioritize_extraction(excerpts, heuristics)
        extracted, extraction_issues = extract(
            provider,
            excerpts,
            settings.model_chunk_chars,
            reserve=later,
            coverage=coverage,
        )
        diagnostics.extend(extraction_issues)
        coverage["model_candidates"] = len(extracted)
        selected = consolidate(
            provider, extracted, settings.model_chunk_chars, later, diagnostics, coverage
        )
        main = [
            make_claim(
                manifest,
                registered[proposal.evidence_id],
                proposal.quote,
                **proposal.model_dump(exclude={"evidence_id", "quote"}),
            )
            for proposal in selected
            if proposal.evidence_id in registered
        ]
        main = list({claim.claim_id: claim for claim in main}.values())
    else:
        main = local_main_claims(
            heuristics, {e.evidence_id: label for e, label in excerpts}, registered
        )

    coverage["main_claims"] = len(main)
    claims = []
    plans = []
    for claim in main:
        claims.append(claim)
        source = registered[claim.source_id]
        for planned in plans_for(claim, source, assets, manifest, registered):
            if isinstance(planned, tuple):
                subclaim, planned = planned
                claims.append(subclaim)
            plans.append(planned)
    if provider:
        by_claim = index(claims, "claim_id")
        unresolved = [
            by_claim[p.claim_id] for p in plans if p.missing and not by_claim[p.claim_id].parent_id
        ]
        alternatives = defaultdict(dict)
        for suggestion in propose(
            provider,
            unresolved,
            list(registered.values()),
            assets,
            settings.model_chunk_chars,
            reserve=context_reserve,
            diagnostics=diagnostics,
        ):
            anchor = by_claim.get(suggestion.claim_id)
            if not anchor or anchor.parent_id:
                continue
            planned = model_plan(anchor, suggestion, registered, assets, set(registered))
            if planned is not None:
                key = json.dumps(planned.parameters, sort_keys=True)
                alternatives[anchor.claim_id][key] = planned
        for index_plan, plan in enumerate(plans):
            if not plan.missing or not alternatives[plan.claim_id]:
                continue
            proposals = list(alternatives[plan.claim_id].values())
            confirmed = [proposal for proposal in proposals if not proposal.missing]
            if len(confirmed) == 1:
                plans[index_plan] = confirmed[0]
            elif len(confirmed) > 1:
                detail = "Multiple proposed comparisons satisfy the available evidence; the intended analysis is ambiguous."
                plan.missing = [detail]
                plan.abstention = Abstention.AMBIGUOUS
                plan.limitations = [
                    Limitation(cause=plan.abstention, detail=detail, evidence_ids=plan.input_ids)
                ]
            elif len(proposals) == 1:
                plans[index_plan] = proposals[0]
        plan_context(provider, plans, by_claim, registered, settings.model_chunk_chars)
    add_profiles(plans, assets)
    code_plans(plans, manifest, evidence)
    return (
        claims,
        plans,
        [SourceQuote(evidence_id=c.source_id, quote=c.text) for c in heuristics],
        coverage,
    )


def scientific_summary(claims, evidence):
    """Summarize scientific content through attributable quotations."""
    if not claims:
        return (
            "El material procesado no aportó una afirmación científica principal con una cita utilizable.",
            [],
        )
    parts = []
    sources = []
    remaining = 150
    for claim in sorted(
        (c for c in claims if not c.parent_id), key=lambda c: c.importance != "central"
    ):
        if evidence[claim.source_id].limitations:
            continue
        if claim.text in {source.quote for source in sources}:
            continue
        excerpt = f"El artículo informa «{claim.text}»"
        excerpt += "" if claim.text.endswith((".", "?", "!")) else "."
        words = len(excerpt.split())
        if words > remaining:
            continue
        parts.append(excerpt)
        sources.append(SourceQuote(evidence_id=claim.source_id, quote=claim.text))
        remaining -= words
    if not parts:
        return "Las afirmaciones principales y sus citas íntegras figuran en el dossier.", []
    return " ".join(parts), sources


def assessment_limitations(manifest, diagnostics, plans):
    output = [notice for plan in plans for notice in plan.limitations]
    for file in manifest.files:
        if file.state == "failed":
            output.append(
                Limitation(
                    cause=Abstention.EXTRACTION,
                    detail=f"The extraction of {file.path} could not be completed. {file.reason or ''}".strip(),
                )
            )
    for detail in manifest.issues:
        if any(
            term in detail.lower()
            for term in ("extraction", "ocr", "parse", "geometry", "skipped", "truncat", "budget")
        ):
            output.append(Limitation(cause=Abstention.EXTRACTION, detail=detail))
    for detail in diagnostics:
        if (
            any(
                term in detail
                for term in (
                    "budget",
                    "Claim chunk",
                    "Planning batch",
                    "consolidation unavailable",
                    "Vision triage could not",
                )
            )
            and detail not in manifest.issues
        ):
            output.append(Limitation(cause=Abstention.API, detail=detail))
    return list({(n.cause, n.detail, tuple(n.evidence_ids)): n for n in output}.values())


def record_result(directory, env, run_id, paper_id, plan, result):
    location = f"checks/{plan.plan_id}.json"
    artifact = ResultsArtifact(
        run_id=run_id,
        paper_id=paper_id,
        environment=env,
        plan=plan.model_dump(mode="json"),
        result=result.model_dump(mode="json", exclude={"artifact", "evidence_id"}),
    )
    write_json(directory / location, artifact)
    if result.state != "executed":
        return result.model_copy(update={"artifact": location}), None
    sha = file_digest(directory / location)
    source = derived(
        EvidenceItem(
            evidence_id="",
            paper_id=paper_id,
            file_id=ResultsArtifact.ID,
            sha256=sha,
            location=ArtifactLocation(pointer="/result"),
            content=f"{result.tool}: {result.value if result.value is not None else 'see result details'}",
            extraction="deterministic scientific executor",
            provenance="locally calculated",
            input_ids=plan.input_ids,
            artifact=location,
            artifact_sha256=sha,
        )
    )
    return result.model_copy(
        update={"artifact": location, "evidence_id": source.evidence_id}
    ), source


def recommendation_for(claims, findings):
    central = {
        claim.claim_id for claim in claims if claim.importance == "central" and not claim.parent_id
    }
    confirmed = [
        finding
        for finding in findings
        if finding.claim_id in central
        and finding.verdict == Verdict.CONTRADICTED
        and finding.scope == Scope.REPRODUCTION
    ]
    if confirmed:
        return Recommendation(
            decision="Major revision",
            confidence="medium",
            reason="A directly reproduced central comparison disagrees at the published precision.",
            claim_ids=[finding.claim_id for finding in confirmed],
        )
    central_findings = [finding for finding in findings if finding.claim_id in central]
    if central_findings and all(
        f.verdict == Verdict.VERIFIED and f.scope == Scope.REPRODUCTION for f in central_findings
    ):
        return Recommendation(
            decision="Accept",
            confidence="low",
            reason="The assessed central calculations were reproduced from the explicitly documented inputs.",
            claim_ids=[finding.claim_id for finding in central_findings],
        )
    return None


def executed_counts(plans, results):
    counts = {"scientific_checks_executed": 0, "data_profiles_executed": 0, "code_executions": 0}
    for plan, result in zip(plans, results, strict=True):
        if result.state != "executed":
            continue
        if plan.method == "profile":
            counts["data_profiles_executed"] += 1
        elif plan.scope == Scope.CODE:
            counts["code_executions"] += 1
        else:
            counts["scientific_checks_executed"] += 1
    return counts


def review_paper(paper, manifest, directory, env, settings, run_id, metrics, inspect):
    diagnostics = []
    with stage(metrics, "ingestion"):
        evidence, assets = ingest(ReadContext(paper, manifest, settings, directory))
    diagnostics.extend(manifest.issues)
    if settings.mode == "offline" and not inspect:
        diagnostics.append(
            "Limited local review; claim extraction and context were not reviewed by a model."
        )
    if not settings.allow_downloads:
        diagnostics.append("Acquisition of public resources was disabled.")
    else:
        from .acquisition import acquire

        with stage(metrics, "public_acquisition"):
            diagnostics.extend(acquire(paper, manifest, evidence, directory, settings))
    provider_type = {"openai": OpenAIProvider, "gemini": GeminiProvider}.get(settings.mode)
    provider = provider_type(settings, directory) if provider_type and not inspect else None
    with stage(metrics, "planning"):
        claims, plans, heuristic_candidates, claim_coverage = selection(
            settings, provider, manifest, evidence, assets, diagnostics, inspect
        )
    if provider:
        with stage(metrics, "vision"):
            diagnostics.extend(vision_diagnostics(provider, evidence, directory))
    results = []
    with stage(metrics, "execution"):
        for plan in plans:
            result = (
                execute_code(settings, paper, manifest, plan)
                if plan.scope == Scope.CODE
                else execute(plan, assets)
            )
            result, computed = record_result(
                directory, env, run_id, manifest.paper_id, plan, result
            )
            results.append(result)
            if computed:
                evidence.append(computed)
    with stage(metrics, "validation"):
        lookup = index(evidence, "evidence_id")
        claim_map = index(claims, "claim_id")
        findings = [
            classify(claim_map[plan.claim_id], plan, result, lookup)
            for plan, result in zip(plans, results, strict=True)
            if plan.claim_id in claim_map
        ]
    if provider:
        metrics.model_calls = provider.calls
        (
            metrics.api_cost,
            metrics.known_api_cost,
            metrics.estimated_api_cost,
            metrics.cost_reason,
        ) = cost(provider.calls, settings)
    recommendation = recommendation_for(claims, findings)
    has_primary = any(
        f.path == manifest.primary and f.allowed and f.state == "read" for f in manifest.files
    )
    state = "complete"
    if not has_primary or not claims:
        state = "partial" if has_primary else "failed"
    elif (
        not recommendation
        or metrics.model_calls == []
        or manifest.issues
        or any("chunk" in diagnostic or "budget" in diagnostic for diagnostic in diagnostics)
        or any(finding.abstention == Abstention.API for finding in findings)
    ):
        state = "partial"
    claim_coverage.update(executed_counts(plans, results))
    summary, summary_sources = scientific_summary(claims, lookup)
    limitations = assessment_limitations(manifest, diagnostics, plans)
    questions = [
        (
            finding.claim_id,
            (
                "¿Qué población, variables y procedimiento permiten ejecutar esta comparación?"
                if finding.kind == "missing_information"
                else "¿Cómo se obtuvo el valor publicado en la comparación localizada?"
            ),
        )
        for finding in findings
        if finding.kind in {"missing_information", "demonstrated_problem"}
        and not claim_map[finding.claim_id].parent_id
    ]
    return ReviewDossier(
        run_id=run_id,
        mode="inspect" if inspect else settings.mode,
        state=state,
        summary=summary,
        manifest=manifest,
        evidence=evidence,
        claims=claims,
        plans=plans,
        results=results,
        findings=findings,
        questions=questions,
        diagnostics=diagnostics,
        limitations=limitations,
        heuristic_candidates=heuristic_candidates,
        claim_coverage=claim_coverage,
        summary_sources=summary_sources,
        recommendation=recommendation,
        recommendation_reason=None
        if recommendation
        else "La cobertura y la evidencia disponible no justifican una recomendación editorial.",
        metrics=metrics,
        environment=env,
    )


def failed(manifest, env, settings, run_id, metrics, error):
    return ReviewDossier(
        run_id=run_id,
        mode=settings.mode,
        state="failed",
        summary="La revisión quedó interrumpida.",
        manifest=manifest,
        evidence=[],
        claims=[],
        plans=[],
        results=[],
        findings=[],
        questions=[],
        diagnostics=[*manifest.issues, f"{type(error).__name__}: {str(error)[:350]}"],
        recommendation=None,
        recommendation_reason="La revisión no terminó.",
        metrics=metrics,
        environment=env,
    )


def compatible_comparisons(dossiers):
    groups = defaultdict(list)
    for dossier in dossiers:
        plans = index(dossier.plans, "plan_id")
        evidence = index(dossier.evidence, "evidence_id")
        for finding in dossier.findings:
            plan = plans[finding.plan_id]
            if (
                finding.verdict == Verdict.UNKNOWN
                or plan.scope != Scope.REPRODUCTION
                or not plan.context.get("population")
                or plan.published is None
            ):
                continue
            inputs = [evidence[key] for key in plan.input_ids]
            tables = [e for e in inputs if e.location.kind in {"csv", "excel", "r_object"}]
            if len(tables) != 1:
                continue
            asset = tables[0]
            transform = {
                key: value for key, value in plan.parameters.items() if key != "model_binding"
            }
            key = identifier(
                "comparison",
                {
                    "population_and_method": plan.context,
                    "table_sha256": asset.sha256,
                    "range": asset.location.model_dump(mode="json"),
                    "transform": transform,
                },
            )
            groups[key].append((dossier.manifest.paper_id, finding, plan))
    conflicts = []
    for key, entries in groups.items():
        for (first_id, first, first_plan), (second_id, second, second_plan) in combinations(
            entries, 2
        ):
            if first_id == second_id:
                continue
            values = [Decimal(p.published) for p in (first_plan, second_plan)]
            tolerance = sum(Decimal(p.tolerance) for p in (first_plan, second_plan))
            if abs(values[0] - values[1]) <= tolerance:
                continue
            conflicts.append(
                {
                    "comparison_id": key,
                    "status": "potential_incompatibility",
                    "basis": "Same exact table range and documented context; rounding intervals do not overlap",
                    "papers": [
                        {
                            "paper_id": paper_id,
                            "claim_id": finding.claim_id,
                            "published": plan.published,
                            "evidence_ids": finding.evidence_ids,
                        }
                        for paper_id, finding, plan in (
                            (first_id, first, first_plan),
                            (second_id, second, second_plan),
                        )
                    ],
                }
            )
    return conflicts


def collection_summary(dossiers, run_id, metrics):
    shared = defaultdict(list)
    for dossier in dossiers:
        for f in dossier.manifest.files:
            if f.kind == "table" and f.allowed and f.sha256 and f.state == "read":
                shared[f.sha256].append(
                    {
                        "paper_id": dossier.manifest.paper_id,
                        "file_id": f.file_id,
                        "path": f.path,
                        "data_class": f.data_class,
                        "evidence_ids": [
                            e.evidence_id for e in dossier.evidence if e.file_id == f.file_id
                        ][:1],
                    }
                )
    states = Counter(dossier.state for dossier in dossiers)
    important = []
    needed = []
    papers = []
    coverage = Counter({"claims_identified": 0, "subclaims": 0, **executed_counts([], [])})
    verdicts = Counter({verdict.value: 0 for verdict in Verdict})
    for dossier in dossiers:
        paper = dossier.manifest.paper_id
        claims = index(dossier.claims, "claim_id")
        finding_counts = count_verdicts(dossier.findings)
        verdicts.update(finding_counts)
        claim_counts = {
            "claims_identified": sum(claim.parent_id is None for claim in dossier.claims),
            "subclaims": sum(claim.parent_id is not None for claim in dossier.claims),
            **executed_counts(dossier.plans, dossier.results),
        }
        coverage.update(claim_counts)
        for finding in dossier.findings:
            if finding.verdict == Verdict.CONTRADICTED or (
                finding.verdict == Verdict.VERIFIED
                and claims[finding.claim_id].importance == "central"
            ):
                important.append({"paper_id": paper, **finding.model_dump(mode="json")})
            if (
                finding.verdict == Verdict.UNKNOWN
                and claims[finding.claim_id].importance == "central"
            ):
                needed.append(
                    {
                        "paper_id": paper,
                        "claim_id": finding.claim_id,
                        "reason": finding.reason,
                        "evidence_ids": finding.evidence_ids,
                    }
                )
        papers.append(
            {
                "paper_id": paper,
                "source": dossier.manifest.source,
                "state": dossier.state,
                "dossier": f"papers/{paper}/dossier.html",
                "files": len(dossier.manifest.files),
                "files_read": sum(f.state == "read" for f in dossier.manifest.files),
                "claims": len(dossier.claims),
                "verdicts": finding_counts,
                "checks_executed": sum(result.state == "executed" for result in dossier.results),
                **claim_counts,
                "citations_resolved": sum(len(f.evidence_ids) for f in dossier.findings),
                "wall_seconds": dossier.metrics.wall_seconds,
                "api_cost_usd": dossier.metrics.api_cost,
                "cache_hit": dossier.metrics.cache_hit,
            }
        )
    return CollectionSummary(
        run_id=run_id,
        detected=len(dossiers),
        dossiers=len(dossiers),
        states={state: states[state] for state in ("complete", "partial", "failed")},
        papers=papers,
        shared_data=[
            {"sha256": sha, "status": "identical_file_bytes", "files": files}
            for sha, files in shared.items()
            if len({f["paper_id"] for f in files}) > 1
        ],
        important_findings=important,
        incompatibilities=compatible_comparisons(dossiers),
        comparison_note="Automatic cross-paper comparisons require demonstrated population, variable, design "
        "and analysis equivalence; identical files alone do not establish comparable studies.",
        evidence_needed=needed,
        coverage=dict(coverage),
        verdicts=dict(verdicts),
        metrics=metrics,
    )


def cache_read(directory, manifest):
    try:
        checkpoint = ReviewDossier.model_validate_json((directory / "dossier.json").read_bytes())
        if checkpoint.state == "failed" or checkpoint.manifest.fingerprint != manifest.fingerprint:
            return None
        validate_dossier(checkpoint, directory)
        return checkpoint
    except (ValueError, KeyError, OSError):
        return None


def run(root, output, settings, *, resume=False, inspect=False):
    start, cpu = perf_counter(), process_time()
    env = environment()
    entries = [
        (paper, inventory(root, paper, primary, notes, settings))
        for paper, primary, notes in discover(root)
    ]
    fingerprint = identifier(
        "run",
        {
            "sources": [(manifest.paper_id, manifest.fingerprint) for _, manifest in entries],
            "settings": settings.model_dump(mode="json"),
            "models": settings.model_names(),
            "environment": env,
            "inspect": inspect,
        },
    )
    checkpoint = output / "run.json"
    if resume:
        prior = json.loads(checkpoint.read_bytes())
        if prior["fingerprint"] != fingerprint:
            raise ValueError("resume rejected: inputs, configuration or implementation changed")
        run_id = prior["run_id"]
    else:
        if checkpoint.exists() or any(path.name != ".lock" for path in output.iterdir()):
            raise ValueError(
                "output directory already contains a run; use --resume or a new directory"
            )
        run_id = "run-" + uuid4().hex
        write_json(
            checkpoint,
            {
                "run_id": run_id,
                "fingerprint": fingerprint,
                "environment": env,
                "configuration": settings.model_dump(mode="json"),
            },
        )
    dossiers = []
    for paper, manifest in entries:
        t0, c0 = perf_counter(), process_time()
        directory = inside(output, f"papers/{manifest.paper_id}")
        directory.mkdir(parents=True, exist_ok=True)
        metrics = RunMetrics(run_id=run_id, paper_id=manifest.paper_id)
        cached = cache_read(directory, manifest) if resume else None
        if cached and (cached.run_id != run_id or cached.environment != env):
            cached = None
        if cached:
            metrics.cache_hit = True
            metrics.wall_seconds = perf_counter() - t0
            metrics.cpu_seconds = process_time() - c0
            # Dossier retains original call traces and cost; per-invocation metrics show reuse.
            dossiers.append(cached.model_copy(update={"metrics": metrics}))
            continue
        try:
            dossier = review_paper(
                paper, manifest, directory, env, settings, run_id, metrics, inspect
            )
            validate_dossier(dossier, directory)
        except Exception as error:
            dossier = failed(manifest, env, settings, run_id, metrics, error)
        metrics.wall_seconds = perf_counter() - t0
        metrics.cpu_seconds = process_time() - c0
        metrics.peak_rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        metrics.api_usage = summarize_usage(metrics.model_calls)
        save(dossier, directory)
        dossiers.append(dossier)
    sqlite_index(output, dossiers, run_id)
    complete_metrics = RunMetrics(
        run_id=run_id,
        wall_seconds=perf_counter() - start,
        cpu_seconds=process_time() - cpu,
        peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        cache_hit=bool(dossiers) and all(d.metrics.cache_hit for d in dossiers),
    )
    complete_metrics.model_calls = [call for d in dossiers for call in d.metrics.model_calls]
    complete_metrics.api_usage = summarize_usage(complete_metrics.model_calls)
    (
        complete_metrics.api_cost,
        complete_metrics.known_api_cost,
        complete_metrics.estimated_api_cost,
        complete_metrics.cost_reason,
    ) = cost(complete_metrics.model_calls, settings)
    summary = collection_summary(dossiers, run_id, complete_metrics)
    write_json(output / "collection.json", summary)
    write_json(
        output / "collection-manifest.json",
        {"run_id": run_id, "papers": [d.manifest.model_dump(mode="json") for d in dossiers]},
    )
    write_json(output / "metrics.json", complete_metrics)
    rows = [d.metrics for d in dossiers] + [complete_metrics]
    csv_text = io.StringIO(newline="")
    writer = csv.writer(csv_text)
    writer.writerow(
        [
            "run_id",
            "paper_id",
            "wall_seconds",
            "cpu_seconds",
            "peak_rss_kib",
            "cache_hit",
            "calls",
            "completed_responses",
            "known_input_tokens",
            "known_output_tokens",
            "attempts_without_token_usage",
            "api_cost_usd",
            "compute_cost_usd",
        ]
    )
    for row in rows:
        usage = row.api_usage or summarize_usage(row.model_calls)
        writer.writerow(
            [
                row.run_id,
                row.paper_id,
                row.wall_seconds,
                row.cpu_seconds,
                row.peak_rss_kib,
                row.cache_hit,
                usage["attempts"],
                usage["completed_responses"],
                usage["known_input_tokens"],
                usage["known_output_tokens"],
                usage["attempts_without_token_usage"],
                row.api_cost,
                row.compute_cost,
            ]
        )
    atom(output / "metrics.csv", csv_text.getvalue())
    write_json(output / "schema-dossier.json", ReviewDossier.model_json_schema())
    write_json(output / "schema-collection.json", CollectionSummary.model_json_schema())
    atom(
        output / "collection.md",
        "# Resumen de colección\n\n"
        + "\n".join(
            f"- {p['source']} · {p['state']} · {p['claims_identified']} afirmaciones · "
            f"{p['subclaims']} subafirmaciones · {p['scientific_checks_executed']} comprobaciones "
            f"científicas · {p['data_profiles_executed']} perfiles · {p['dossier']}"
            for p in summary.papers
        )
        + "\n\n"
        + summary.comparison_note
        + "\n",
    )
    return summary
