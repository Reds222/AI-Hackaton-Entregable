import base64
import importlib.metadata
import json
import os
import re
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import Field

from .binding import (
    dictionary_entry,
    normalized,
    outcome_key,
    population_key,
    published_measurement,
    unit_name,
)
from .contracts import Binding, Contract, SourceQuote
from .settings import Settings
from .storage import digest, write_json

PROMPTS = Path(__file__).with_name("prompts")


class Candidate(Contract):
    evidence_id: str
    quote: str
    importance: Literal["central", "supporting"]
    population: str | None
    outcome: str | None
    comparison: str | None
    unit: str | None
    conditions: str | None
    supporting_sources: list[SourceQuote] = Field(default_factory=list)


class Extraction(Contract):
    claims: list[Candidate]


class ContextAssessment(Contract):
    evidence_id: str
    quote: str
    comparable: bool
    reason: str


def prompt_versions():
    return {path.name: digest(path.read_bytes()) for path in sorted(PROMPTS.glob("*.txt"))}


def assert_configured(settings):
    providers = {"openai": ("OpenAI", "OPENAI_API_KEY"), "gemini": ("Gemini", "GEMINI_API_KEY")}
    configured = providers.get(settings.mode)
    if configured is None:
        return
    provider, key = configured
    models = settings.model_names()
    if not os.getenv(key, "").strip() or not (models["fast"] or "").strip():
        raise ValueError(f"{provider} mode requires {key} and a configured fast or reasoning model")
    if settings.mode == "gemini" and any(
        model and not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]*", model)
        for model in models.values()
    ):
        raise ValueError("Gemini mode requires Gemini model IDs for the configured roles")


class OpenAIProvider:
    def __init__(self, settings: Settings, output: Path):
        from openai import OpenAI

        assert_configured(settings)
        self.models = settings.model_names()
        # The data owner activates this mode explicitly. Disable SDK storage for manuscripts.
        self.client = OpenAI(max_retries=0, timeout=45, base_url="https://api.openai.com/v1")
        self.output = output
        self.max_calls = settings.max_model_calls
        self.calls: list[dict] = []

    @property
    def remaining(self):
        return self.max_calls - len(self.calls)

    def ask(self, prompt, payload, response_model, role="fast", image=None, *, reserve=0):
        from openai import APIConnectionError, APIStatusError, RateLimitError

        prompt_file = PROMPTS / f"{prompt}-v1.txt"
        instructions = prompt_file.read_text(encoding="utf-8")
        response = None
        for retry in range(2):
            if self.remaining <= reserve:
                raise ValueError(
                    f"{prompt} budget exhausted; {reserve} attempts reserved for later stages"
                )
            start = perf_counter()
            index = len(self.calls) + 1
            record = {
                "provider": "openai",
                "requested_model": self.models[role],
                "returned_model": None,
                "sdk_version": importlib.metadata.version("openai"),
                "prompt": prompt_file.name,
                "prompt_sha256": digest(instructions.encode()),
                "retry": retry,
                "usage": None,
                "store": False,
                "max_output_tokens": 3500,
                "status": "error",
            }
            self.calls.append(record)
            request = {
                "model": self.models[role],
                "instructions": instructions,
                "input": json.dumps(payload, ensure_ascii=False),
                "text_format": response_model,
                "max_output_tokens": 3500,
                "store": False,
            }
            if image:
                request["input"] = [
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": request["input"]},
                            {
                                "type": "input_image",
                                "detail": "high",
                                "image_url": "data:image/png;base64,"
                                + base64.b64encode(image).decode(),
                            },
                        ],
                    }
                ]
            try:
                response = self.client.responses.parse(**request)
                record.update(
                    returned_model=response.model,
                    status=response.status,
                    usage=response.usage.model_dump(mode="json") if response.usage else None,
                )
                record["response_id"] = response.id
                if response.status != "completed" or response.output_parsed is None:
                    record["status"] = "incomplete_or_refused"
                    raise ValueError("provider output incomplete, refused or unavailable")
                return response.output_parsed
            except (APIConnectionError, RateLimitError, APIStatusError) as error:
                record.update(
                    error=type(error).__name__, http_status=getattr(error, "status_code", None)
                )
                if retry or (
                    isinstance(error, APIStatusError)
                    and error.status_code not in {429, 500, 502, 503, 504}
                ):
                    raise ValueError(f"OpenAI request failed: {type(error).__name__}") from None
            except Exception as error:
                record["error"] = type(error).__name__
                raise ValueError(f"OpenAI output failed validation: {record['status']}") from None
            finally:
                record["seconds"] = perf_counter() - start
                write_json(
                    self.output / f"provider/call-{index:03}.json",
                    {
                        "request": {
                            "payload": payload,
                            "role": role,
                            "image_sha256": digest(image) if image else None,
                        },
                        "record": record,
                        "response": response.output_parsed.model_dump(mode="json")
                        if response and response.output_parsed is not None
                        else None,
                    },
                )
        raise ValueError("OpenAI request exhausted retries")


def extract(provider, candidates, chunk_chars, *, reserve=0, coverage=None):
    chunks = []
    batch = []
    size = 0
    for source, section in candidates:
        if len(source.content) > chunk_chars:
            continue
        if batch and size + len(source.content) > chunk_chars:
            chunks.append(batch)
            batch, size = [], 0
        batch.append(
            {"evidence_id": source.evidence_id, "section": section, "text": source.content}
        )
        size += len(source.content) + 120
    if batch:
        chunks.append(batch)
    output = []
    issues = []
    reviewed = 0
    for index, chunk in enumerate(chunks, 1):
        if provider.remaining <= reserve:
            issues.append(
                f"Model call budget left {len(chunks) - index + 1} claim chunks unreviewed"
            )
            break
        authorized = {row["evidence_id"]: row["text"] for row in chunk}
        try:
            options = {"reserve": reserve} if reserve else {}
            response = provider.ask("claims", chunk, Extraction, **options)
            reviewed += len(chunk)
            for claim in response.claims:
                if not claim.quote.strip() or claim.quote not in authorized.get(
                    claim.evidence_id, ""
                ):
                    issues.append("Rejected a model excerpt with no verbatim authorized anchor")
                    continue
                for field in ("population", "outcome", "comparison", "unit", "conditions"):
                    value = getattr(claim, field)
                    if value is not None and value not in authorized[claim.evidence_id]:
                        setattr(claim, field, None)
                claim.supporting_sources = [
                    anchor
                    for anchor in claim.supporting_sources
                    if anchor.quote.strip()
                    and anchor.quote in authorized.get(anchor.evidence_id, "")
                ]
                output.append(claim)
        except ValueError as error:
            issues.append(f"Claim chunk {index}/{len(chunks)}: {error}")
    if coverage is not None:
        coverage.update(eligible_fragments=len(candidates), model_reviewed_fragments=reviewed)
    return output, issues


class ClaimGroup(Contract):
    representative: int
    equivalents: list[int]


class ClaimGroups(Contract):
    groups: list[ClaimGroup]


def claim_key(claim):
    # A whole-sentence measurement can vary in wording but not in its estimand or precision.
    parsed = published_measurement(claim.quote, whole_sentence=True)
    qualifiers = (claim.comparison, claim.conditions)
    if parsed:
        outcome = outcome_key(parsed["outcome"])
        population = population_key(parsed["population"])
        unit = unit_name(parsed["unit"])
        if (
            (not claim.outcome or outcome_key(claim.outcome) == outcome)
            and (not claim.population or population_key(claim.population) == population)
            and (not claim.unit or unit_name(claim.unit) == unit)
        ):
            value = Decimal(parsed["value"])
            return (
                "measurement",
                parsed["method"],
                outcome,
                population,
                value,
                value.as_tuple().exponent,
                unit,
                *qualifiers,
            )
    return (
        "quote",
        claim.quote.casefold().strip(),
        claim.population,
        claim.outcome,
        claim.unit,
        *qualifiers,
    )


def merge_citations(primary, other):
    sources = [
        *primary.supporting_sources,
        SourceQuote(evidence_id=other.evidence_id, quote=other.quote),
        *other.supporting_sources,
    ]
    own = (primary.evidence_id, primary.quote)
    primary.supporting_sources = list(
        {
            (source.evidence_id, source.quote): source
            for source in sources
            if (source.evidence_id, source.quote) != own
        }.values()
    )
    if other.importance == "central":
        primary.importance = "central"


def consolidate(provider, extracted, chunk_chars, reserve, diagnostics, coverage=None):
    selected = {}
    for claim in extracted:
        key = claim_key(claim)
        if key in selected:
            merge_citations(selected[key], claim)
        else:
            selected[key] = claim
    claims = list(selected.values())
    if len(claims) < 2 or provider.remaining <= reserve:
        return claims
    payload = [
        {
            "candidate": i,
            "quote": claim.quote,
            "population": claim.population,
            "outcome": claim.outcome,
            "comparison": claim.comparison,
            "unit": claim.unit,
            "conditions": claim.conditions,
            "importance": claim.importance,
        }
        for i, claim in enumerate(claims)
    ]
    batch = []
    size = 2
    for row in sorted(payload, key=lambda entry: entry["importance"] != "central"):
        cost = len(json.dumps(row, ensure_ascii=False)) + 2
        if size + cost <= chunk_chars:
            batch.append(row)
            size += cost
    if len(batch) < 2:
        diagnostics.append(
            "Claim consolidation exceeded its context budget; verifiable duplicates were consolidated."
        )
        return claims
    sent = {row["candidate"] for row in batch}
    if len(sent) < len(claims):
        diagnostics.append(
            "Claim consolidation context budget covered a subset of the model-selected claims."
        )
    try:
        decision = provider.ask("consolidate", batch, ClaimGroups, reserve=reserve)
    except ValueError as error:
        diagnostics.append(f"Claim consolidation unavailable: {error}")
        return claims
    if coverage is not None:
        coverage["model_consolidated_candidates"] = len(sent)
    accepted = {}
    for group in decision.groups:
        if group.representative not in sent:
            diagnostics.append("Ignored a consolidation reference outside the extracted claim set.")
            continue
        primary = claims[group.representative]
        accepted[group.representative] = primary
        for index in group.equivalents:
            if index not in sent or index == group.representative:
                continue
            # Equivalent keys were merged before the model call; keep any distinct
            # measurements the model mistakenly grouped with the representative.
            accepted[index] = claims[index]
    if not accepted:
        diagnostics.append(
            "Claim consolidation returned no valid representatives; source-anchored candidates were retained."
        )
        return claims
    accepted.update({i: claim for i, claim in enumerate(claims) if i not in sent})
    return list(accepted.values())


def summarize_usage(calls):
    totals = {
        "attempts": len(calls),
        "completed_responses": 0,
        "known_input_tokens": 0,
        "known_output_tokens": 0,
        "attempts_without_token_usage": 0,
    }
    for call in calls:
        totals["completed_responses"] += call.get("status") == "completed"
        usage = call.get("usage") or {}
        for field in ("input_tokens", "output_tokens"):
            totals[f"known_{field}"] += usage.get(field) or 0
        totals["attempts_without_token_usage"] += any(
            usage.get(field) is None for field in ("input_tokens", "output_tokens")
        )
    return totals


def cost(calls, settings):
    if not calls:
        return 0.0, 0.0, None, None
    known = 0.0
    estimated = 0.0
    incomplete = False
    used_estimate = False
    for call in calls:
        rates = settings.pricing.get(call.get("returned_model") or "")
        usage = call.get("usage")
        if (
            not rates
            or not usage
            or any(usage.get(key) is None for key in ("input_tokens", "output_tokens"))
        ):
            incomplete = True
            continue
        details = usage.get("input_tokens_details") or {}
        cached = details.get("cached_tokens", 0)
        prompt = usage["input_tokens"]
        if (
            not isinstance(cached, int)
            or not 0 <= cached <= prompt
            or (cached and rates.cached_input_per_million is None)
        ):
            incomplete = True
            continue
        price = (
            (prompt - cached) * rates.input_per_million
            + cached * (rates.cached_input_per_million or 0)
            + usage["output_tokens"] * rates.output_per_million
        ) / 1_000_000
        if rates.estimated:
            used_estimate = True
            estimated += price
        else:
            known += price
    reason = "Missing usage or applicable price for one or more attempts" if incomplete else None
    return (
        None if incomplete or used_estimate else known,
        known,
        known + estimated if used_estimate else None,
        reason,
    )


class Bindings(Contract):
    plans: list[Binding]


def propose(provider, claims, evidence, assets, character_budget, *, reserve=1, diagnostics=None):
    if not assets or not claims:
        return []
    notes = [] if diagnostics is None else diagnostics
    if provider.remaining <= reserve:
        notes.append("The model call budget reserved for context left no planning attempt.")
        return []
    descriptors = []
    descriptor_size = 0
    for key, asset in assets.items():
        if asset.evidence.limitations:
            continue
        descriptor = {
            "id": key,
            "path": asset.file.path,
            "source": asset.file.data_class,
            "rows": len(asset.frame),
            "columns": list(asset.frame.columns),
            "sheet": getattr(asset.evidence.location, "sheet", None),
        }
        cost = len(json.dumps(descriptor, ensure_ascii=False))
        if cost + descriptor_size > character_budget // 3:
            notes.append("A table descriptor exceeded the planning context budget.")
            continue
        descriptors.append(descriptor)
        descriptor_size += cost
    if not descriptors:
        return []
    sources = [
        source
        for source in evidence
        if not source.limitations
        and (
            not source.extraction.lower().endswith(" row")
            or bool(
                {"unit", "units", "variable", "column", "label"}
                & dictionary_entry(source.content).keys()
            )
        )
    ]
    proposals = []
    batch = []
    size = 0
    batches = []
    for claim in claims:
        row = {
            "id": claim.claim_id,
            "quote": claim.text,
            "population": claim.population,
            "outcome": claim.outcome,
        }
        cost = len(json.dumps(row, ensure_ascii=False))
        if batch and size + cost > character_budget // 3:
            batches.append(batch)
            size, batch = 0, []
        batch.append(row)
        size += cost
    if batch:
        batches.append(batch)
    file_strings = [row["path"].rsplit("/", 1)[-1].casefold() for row in descriptors]
    for index, batch in enumerate(batches, 1):
        if provider.remaining <= reserve:
            notes.append(
                f"Model call budget left {len(batches) - index + 1} planning batches unreviewed."
            )
            break
        keywords = set(
            normalized(
                " ".join(
                    f"{r['outcome'] or ''} {r['population'] or ''} {r['quote']}" for r in batch
                )
            ).split()
        )
        keywords -= {
            "with",
            "from",
            "the",
            "for",
            "was",
            "were",
            "and",
            "had",
            "have",
            "this",
            "that",
            "in",
            "of",
        }

        def rank(source):
            content = source.content.casefold()
            score = 3 * any(name in content for name in file_strings)
            score += 2 * bool(
                re.search(
                    r"\b(?:column|dictionary|unit|measured|included|row|missing|records|methods|median|mean|scores)\b",
                    content,
                )
            )
            score += min(5, len(keywords.intersection(normalized(content).split())))
            return score

        excerpts = []
        size = 0
        for source in sorted(sources, key=rank, reverse=True):
            row = {"id": source.evidence_id, "quote": source.content}
            cost = len(json.dumps(row, ensure_ascii=False))
            if size + cost > character_budget // 3:
                continue
            excerpts.append(row)
            size += cost
        if not excerpts:
            notes.append("No authorized source fragment fit the planning context budget.")
            continue
        sent_claim_ids = {row["id"] for row in batch}
        sent_table_ids = {row["id"] for row in descriptors}
        sent_ids = {row["id"] for row in excerpts}
        try:
            response = provider.ask(
                "plans",
                {"claims": batch, "sources": excerpts, "tables": descriptors},
                Bindings,
                role="reasoning",
                reserve=reserve,
            )
        except ValueError as error:
            notes.append(f"Planning batch {index}/{len(batches)}: {error}")
            continue
        for suggestion in response.plans:
            if (
                suggestion.claim_id in sent_claim_ids
                and suggestion.table_id in sent_table_ids
                and all(anchor.evidence_id in sent_ids for anchor in suggestion.proof)
                and (not suggestion.method_id or suggestion.method_id in sent_ids)
            ):
                proposals.append(suggestion)
            else:
                notes.append(
                    "Rejected a plan referencing a claim, table or fragment outside its request."
                )
    return proposals


class VisionAssessment(Contract):
    evidence_id: str
    legible: bool
    observation: str


def vision_diagnostics(provider, evidence, directory):
    if not provider.models["vision"]:
        return []
    diagnostics = []
    pages = set()
    for source in evidence:
        artifact = source.artifact
        if not artifact or source.extraction != "Tesseract TSV" or artifact in pages:
            continue
        if len(pages) >= 3 or provider.remaining <= 3:
            break
        pages.add(artifact)
        try:
            from .storage import inside

            response = provider.ask(
                "vision",
                {"evidence_id": source.evidence_id, "page": source.location.page},
                VisionAssessment,
                role="vision",
                image=inside(directory, artifact).read_bytes(),
            )
            if response.evidence_id != source.evidence_id:
                diagnostics.append("Vision triage returned an invalid page anchor.")
            else:
                status = "legible" if response.legible else "ambiguous"
                diagnostics.append(
                    f"Vision readability triage: {status} ({source.evidence_id}); "
                    "numeric transcription still requires reliable source evidence."
                )
        except (OSError, ValueError) as error:
            diagnostics.append(f"Vision triage could not run: {type(error).__name__}")
    return diagnostics
