from collections import Counter
from pathlib import Path
from typing import Any, ClassVar

from .binding import resolve_binding, scope_for
from .contracts import (
    Abstention,
    Binding,
    CheckPlan,
    Contract,
    Finding,
    ReviewDossier,
    Scope,
    Verdict,
)
from .planning import SOURCE, anchored_ratio
from .science import matches, rounding_tolerance
from .storage import evidence_identifier, file_digest, inside


def classify(claim, plan, result, evidence) -> Finding:
    referenced = list(dict.fromkeys([claim.source_id, *plan.input_ids]))
    for key in referenced:
        if key not in evidence:
            raise ValueError(f"unresolved evidence ID: {key}")
    source = evidence[claim.source_id]
    verdict = Verdict.UNKNOWN
    confidence = "low"
    kind = "missing_information"
    reason = result.reason or "Evidence is insufficient for the specified scope."
    abstention = plan.abstention
    if result.evidence_id:
        referenced.append(result.evidence_id)
    if result.state == "error":
        if result.reason and ("unsupported" in result.reason or "not implemented" in result.reason):
            abstention = Abstention.UNSUPPORTED
        else:
            abstention = Abstention.AMBIGUOUS
    if abstention in {Abstention.API, Abstention.EXTRACTION, Abstention.UNSUPPORTED}:
        kind = "system_limit"
    if result.state == "executed" and plan.published is not None and result.value is not None:
        if source.limitations:
            reason = "The source has unresolved extraction limitations."
            abstention, kind = Abstention.EXTRACTION, "system_limit"
        elif not semantics(claim, plan, evidence) or not conversion_recorded(plan, result):
            reason = "The source, comparison context or recorded unit conversion did not pass scientific validation."
            abstention = Abstention.AMBIGUOUS
        else:
            verified = matches(result.value, plan.published)
            verdict = Verdict.VERIFIED if verified else Verdict.CONTRADICTED
            confidence = "high" if plan.scope == Scope.INTERNAL else "medium"
            kind = "supported" if verified else "demonstrated_problem"
            reason = (
                f"Computed {result.value}; published {plan.published}. "
                f"Comparison uses rounding at the published decimal precision ({plan.scope.value})."
            )
    return Finding(
        claim_id=claim.claim_id,
        plan_id=plan.plan_id,
        verdict=verdict,
        scope=plan.scope,
        confidence=confidence,
        reason=reason,
        evidence_ids=referenced,
        kind=kind,
        abstention=abstention,
    )


def conversion_recorded(plan, result):
    if not plan.parameters.get("binding"):
        return True
    from decimal import Decimal, InvalidOperation

    details = result.details
    if any(
        details.get(key) != plan.context.get(key) or key not in details
        for key in ("source_unit", "target_unit")
    ):
        return False
    try:
        factor = Decimal(details["conversion_factor"])
        return factor == Decimal(plan.context["unit_factor"]) and Decimal(
            details["source_value"]
        ) * factor == Decimal(result.value)
    except (KeyError, TypeError, InvalidOperation):
        return False


def semantics(claim, plan, evidence):
    if plan.published is None or plan.tolerance != rounding_tolerance(plan.published):
        return False
    if (
        not plan.input_ids
        or plan.input_ids[0] != claim.source_id
        or claim.text not in evidence[claim.source_id].content
    ):
        return False
    if plan.scope == Scope.INTERNAL:
        return (
            plan.method == "ratio"
            and claim.parent_id is not None
            and anchored_ratio(claim.text)
            == (
                plan.parameters.get("numerator"),
                plan.parameters.get("denominator"),
                plan.published,
            )
        )
    payload = plan.parameters.get("binding")
    if payload:
        binding = Binding.model_validate(payload)
        table = evidence.get(binding.table_id)
        if (
            not table
            or table.evidence_id not in plan.input_ids
            or plan.scope != scope_for(binding.method)
            or any(
                getattr(binding, key) != plan.parameters.get(key)
                for key in ("field", "rows", "other", "identifier", "comparison")
            )
            or binding.published != plan.published
            or binding.method != plan.method
        ):
            return False
        guarded = {key: evidence[key] for key in plan.input_ids}
        issues, units, _ = resolve_binding(
            claim,
            binding,
            guarded,
            table,
            plan.parameters["table_path"],
            getattr(table.location, "sheet", None),
        )
        return not issues and all(plan.context.get(key) == value for key, value in units.items())
    # Historical offline outputs use the compact claim syntax with no structured proof.
    # Model plans in the former format lack independently verified units and outcome.
    if plan.parameters.get("model_binding"):
        return False
    binding = SOURCE.fullmatch(claim.text)
    if binding is None or len(plan.input_ids) != 2:
        return False
    asset = evidence[plan.input_ids[1]]
    return (
        binding["value"] == plan.published
        and binding["population"] == plan.context.get("population")
        and binding["unit"] == plan.context.get("unit")
        and binding["field"] == plan.context.get("outcome")
        and binding["field"] == plan.parameters.get("field")
        and getattr(asset.location, "sheet", None) == binding["sheet"]
        and asset.location.kind in {"csv", "excel", "r_object"}
        and not asset.limitations
    )


def index(items, key):
    values = [getattr(item, key) for item in items]
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {key}")
    return dict(zip(values, items, strict=True))


def source_key(item):
    return (
        item.file_id,
        item.sha256,
        item.location.model_dump_json(),
        item.content,
        item.extraction,
        tuple(item.limitations),
    )


def validate_dossier(dossier: ReviewDossier, directory: Path, replay=None):
    evidence = index(dossier.evidence, "evidence_id")
    claims = index(dossier.claims, "claim_id")
    plans = index(dossier.plans, "plan_id")
    results = index(dossier.results, "plan_id")
    files = index(dossier.manifest.files, "file_id")
    for source in files.values():
        if source.provenance.startswith("Public resource cited by "):
            if not source.sha256 or file_digest(inside(directory, source.path)) != source.sha256:
                raise ValueError("public acquisition does not resolve to its recorded bytes")
    if set(plans) != set(results):
        raise ValueError("plans and execution records differ")
    for e in dossier.evidence:
        if e.paper_id != dossier.manifest.paper_id or evidence_identifier(e) != e.evidence_id:
            raise ValueError(f"evidence identity or paper mismatch: {e.evidence_id}")
        if e.artifact:
            if (
                not e.artifact_sha256
                or file_digest(inside(directory, e.artifact)) != e.artifact_sha256
            ):
                raise ValueError(f"artifact hash mismatch: {e.artifact}")
        if e.location.kind == "artifact":
            if not e.artifact or e.file_id != ResultsArtifact.ID or e.sha256 != e.artifact_sha256:
                raise ValueError("computed evidence does not identify a stored result")
            if not e.input_ids or any(
                key not in evidence or evidence[key].location.kind == "artifact"
                for key in e.input_ids
            ):
                raise ValueError("computed evidence lacks original inputs")
        else:
            source = files.get(e.file_id)
            if source is None or not source.allowed or source.sha256 != e.sha256:
                raise ValueError(f"unauthorized or mismatched source: {e.evidence_id}")
            if replay is not None and source_key(e) not in replay:
                raise ValueError(f"locator does not resolve in original input: {e.evidence_id}")
    for claim in dossier.claims:
        if (
            not claim.text
            or claim.source_id not in evidence
            or claim.text not in evidence[claim.source_id].content
        ):
            raise ValueError(f"claim has no verbatim anchor: {claim.claim_id}")
        if any(
            item.evidence_id not in evidence
            or not item.quote.strip()
            or item.quote not in evidence[item.evidence_id].content
            or evidence[item.evidence_id].location.kind == "artifact"
            for item in claim.supporting_sources
        ):
            raise ValueError("consolidated claim has an invalid supporting citation")
        if claim.parent_id and (
            claim.parent_id not in claims
            or claims[claim.parent_id].source_id != claim.source_id
            or claims[claim.parent_id].parent_id is not None
        ):
            raise ValueError("invalid parent claim")
    for quote in [*dossier.summary_sources, *dossier.heuristic_candidates]:
        if (
            quote.evidence_id not in evidence
            or not quote.quote.strip()
            or quote.quote not in evidence[quote.evidence_id].content
            or evidence[quote.evidence_id].location.kind == "artifact"
        ):
            raise ValueError("dossier summary or heuristic candidate lacks an authorized source")
    if dossier.claim_coverage and any(
        quote.quote not in dossier.summary for quote in dossier.summary_sources
    ):
        raise ValueError("dossier summary diverges from an attributed quotation")
    if any(key not in evidence for notice in dossier.limitations for key in notice.evidence_ids):
        raise ValueError("dossier diagnostics contain an unresolved citation")
    findings_count = Counter()
    for finding in dossier.findings:
        plan = plans[finding.plan_id]
        claim = claims[finding.claim_id]
        result = results[finding.plan_id]
        if plan.claim_id != claim.claim_id:
            raise ValueError("plan and finding concern different claims")
        if result.state == "executed" and plan.scope in {Scope.AGGREGATE, Scope.REPRODUCTION}:
            binding = plan.parameters.get("binding")
            if dossier.claim_coverage and not binding:
                raise ValueError("executed scientific comparison lacks a role-based source binding")
            if binding:
                table = evidence[binding["table_id"]]
                file = files[table.file_id]
                if (
                    file.path != plan.parameters.get("table_path")
                    or file.kind != "table"
                    or (
                        plan.scope == Scope.REPRODUCTION
                        and (
                            file.data_class in {"aggregate", "transcribed"}
                            or "result-like filename" in file.provenance
                        )
                    )
                ):
                    raise ValueError(
                        "the recorded table path or provenance is incompatible with the comparison"
                    )
        if classify(claim, plan, result, evidence) != finding:
            raise ValueError(f"finding does not follow the cited check: {finding.plan_id}")
        findings_count[finding.claim_id] += 1
    if set(findings_count) != set(claims) or any(number != 1 for number in findings_count.values()):
        raise ValueError("each claim must have its own finding")
    for result in dossier.results:
        plan = plans[result.plan_id]
        if any(
            key not in evidence or evidence[key].location.kind == "artifact"
            for key in plan.input_ids
        ):
            raise ValueError("check references inadmissible inputs")
        if result.state == "executed" and plan.missing:
            raise ValueError("check executed despite missing prerequisites")
        if result.artifact is None:
            raise ValueError("check lacks a registered runner record")
        if result.state == "executed":
            saved = evidence[result.evidence_id]
            if saved.input_ids != plan.input_ids or saved.artifact != result.artifact:
                raise ValueError("computed evidence and check do not share original inputs")
        elif result.evidence_id is not None:
            raise ValueError("blocked or failed check cannot produce scientific evidence")
        artifact = ResultsArtifact.model_validate_json(
            inside(directory, result.artifact).read_bytes()
        )
        expected = result.model_dump(mode="json", exclude={"artifact", "evidence_id"})
        if (
            artifact.result != expected
            or CheckPlan.model_validate(artifact.plan) != plan
            or artifact.run_id != dossier.run_id
            or artifact.paper_id != dossier.manifest.paper_id
            or artifact.environment != dossier.environment
        ):
            raise ValueError("check result is inconsistent with its executed artifact")
    if any(claim_id not in claims for claim_id, _ in dossier.questions):
        raise ValueError("question has no recorded claim")
    if dossier.recommendation and any(
        key not in claims for key in dossier.recommendation.claim_ids
    ):
        raise ValueError("recommendation cites an unknown claim")


class ResultsArtifact(Contract):
    ID: ClassVar[str] = "calculated"
    run_id: str
    paper_id: str
    plan: dict[str, Any]
    result: dict[str, Any]
    environment: dict[str, str]
