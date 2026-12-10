"""Resolve cited analysis requirements before comparing numerical results."""

import ast
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import PurePosixPath

from .contracts import Abstention, Limitation, PlanProof, Scope
from .science import NUMERIC

METHODS = {
    "average": "mean",
    "mean": "mean",
    "median": "median",
    "sample sd": "sample_sd",
    "sample standard deviation": "sample_sd",
    "count": "count",
    "share": "share",
    "binary proportion": "share",
    "wilson lower": "wilson_lower",
    "wilson upper": "wilson_upper",
    "ols coefficient": "ols",
    "welch p": "welch",
    "bh adjusted p": "bh",
    "score auc": "auc",
    "roc auc": "auc",
    "aggregate share": "aggregate_share",
}
METHOD_TERMS = {
    "mean": r"\b(?:mean|average)\b",
    "median": r"\bmedian\b",
    "sample_sd": r"\bsample (?:SD|standard deviation)\b",
    "count": r"\bcount\b",
    "share": r"\b(?:binary (?:share|proportion)|share)\b",
    "wilson_lower": r"\b95\s*%\s+Wilson (?:interval|confidence interval)\b",
    "wilson_upper": r"\b95\s*%\s+Wilson (?:interval|confidence interval)\b",
    "ols": r"\b(?:ordinary least squares|OLS)\b.{0,180}\b(?:with an? |including an? )intercept\b",
    "welch": r"\b(?:two-sided Welch|Welch.{0,80}two-sided)\b",
    "bh": r"\bBenjamini[–-]Hochberg\b",
    "auc": r"\b(?:ROC AUC|area under the receiver operating characteristic curve)\b",
    "aggregate_share": r"\bmutually exclusive and exhaustive (?:groups|strata|rows)\b",
}
PROOF_ROLES = (
    "method",
    "dataset",
    "population",
    "outcome",
    "units",
    "analysis_unit",
    "rows",
    "inclusion",
    "missing",
    "provenance",
    "predictors",
    "contrast",
)
UNIT_TOKEN = r"[%\w][%\w/·µμ^-]*"
method_alternatives = "|".join(sorted(map(re.escape, METHODS), key=len, reverse=True))
OUTCOME = r"(?P<outcome>(?:change\s+in\s+[^,;]+?|(?!change\s+in\b)[^,;]+?))"
STATISTIC = rf"(?:the\s+)?(?P<method>{method_alternatives})(?:\s+of)?\s+{OUTCOME}"
QUANTITY = rf"(?P<value>{NUMERIC})\s*(?P<unit>{UNIT_TOKEN})(?=\s|[.,;)]|$)"
VALUE = rf"(?:was|reached|equal(?:l)?ed|averaged|measured)\s+{QUANTITY}"
PUBLICATION = (
    re.compile(rf"^(?:in|for|among)\s+(?P<population>[^,;]+),\s+{STATISTIC}\s+{VALUE}", re.I),
    re.compile(rf"^{STATISTIC}\s+(?:in|for|among)\s+(?P<population>[^,;]+?)\s+{VALUE}", re.I),
    re.compile(rf"^{STATISTIC}\s+{VALUE}\s+(?:in|for|among)\s+(?P<population>[^.;!?]+)", re.I),
    re.compile(
        rf"^(?:in|for|among)\s+(?P<population>[^,;]+),\s+(?P<outcome>[^,;]+?)\s+"
        rf"(?P<method>averaged|was\s+on\s+average)\s+{QUANTITY}",
        re.I,
    ),
)

INCLUSION = r"\b(?:all|every|each)\s+(?:eligible\s+)?(?:rows?|records?|observations?|cases?)\b|\b(?:no|zero)\s+(?:rows?\s+were\s+)?exclu\w*|\bwithout (?:filtering|exclusions)\b"
NO_MISSING = r"\b(?:no|zero|without)\s+missing\b|\b(?:no|zero)\s+\w+\s+(?:were|was)\s+missing\b|\b(?:complete values|no blanks|no nulls)\b|\b(?:every|each|all)\s+\w+\s+(?:had|has|have)\s+(?:a value|complete)\b"
RAW = r"\b(?:raw|unaggregated|individual[- ]level|participant[- ]level|per[- ]subject)\s+(?:independent\s+)?(?:data|observations|measurements|records|rows|readings)\b"
FIXED = r"\b(?:fixed|precomputed|saved|supplied|exported|held-out)\s+(?:(?:model|prediction|risk)\s+)?(?:scores|predictions)\b"
FAMILY_UNITS = {
    "m": ("length", "1"),
    "cm": ("length", ".01"),
    "mm": ("length", ".001"),
    "km": ("length", "1000"),
    "µm": ("length", ".000001"),
    "kg": ("mass", "1"),
    "g": ("mass", ".001"),
    "mg": ("mass", ".000001"),
    "s": ("time", "1"),
    "ms": ("time", ".001"),
    "min": ("time", "60"),
    "h": ("time", "3600"),
}
UNIT_ALIASES = {
    "meter": "m",
    "metre": "m",
    "meters": "m",
    "metres": "m",
    "centimeter": "cm",
    "centimetre": "cm",
    "centimeters": "cm",
    "centimetres": "cm",
    "millimeters": "mm",
    "millimetres": "mm",
    "μm": "µm",
    "um": "µm",
    "kilogram": "kg",
    "kilograms": "kg",
    "grams": "g",
    "seconds": "s",
    "percent": "%",
    "probability": "unitless",
}


def normalized(value):
    return " ".join(re.findall(r"\w+", (value or "").casefold().replace("_", " ")))


WEIGHT_LABELS = {"weight", "body weight", "body mass"}


def weight_estimand(value):
    label = normalized(value).removeprefix("the ")
    if label in WEIGHT_LABELS:
        return "body weight"
    if label in {f"change in {outcome}" for outcome in WEIGHT_LABELS} | {
        f"{outcome} change" for outcome in WEIGHT_LABELS
    }:
        return "change in body weight"
    return None


def outcome_key(value):
    # Canonicalize only known equivalents; retain time, direction and relative-scale qualifiers.
    return weight_estimand(value) or normalized(value)


def population_key(value):
    return normalized(value).removeprefix("the ")


def word_literal(value, text):
    return bool(value and re.search(rf"(?<![\w.]){re.escape(value)}(?!\w)", text, re.I))


def unit_name(value):
    return UNIT_ALIASES.get(value, value)


def published_measurement(text, *, whole_sentence=False):
    text = text.strip()
    for pattern in PUBLICATION:
        match = pattern.match(text)
        if match and (not whole_sentence or text[match.end() :].strip() in {"", "."}):
            values = match.groupdict()
            method = normalized(values["method"])
            values["method"] = (
                "mean" if method in {"averaged", "was on average"} else METHODS[method]
            )
            if values["method"] in {"ols", "welch", "bh"}:
                values["outcome"] = re.split(r"\s+(?:with|for)\s+", values["outcome"], maxsplit=1)[
                    0
                ]
            return values
    return None


def file_matches(path, sheet, quote):
    name = PurePosixPath(path).name
    return word_literal(name, quote) and (sheet is None or word_literal(sheet, quote))


def dictionary_entry(quote):
    if quote.startswith("{") and len(quote) < 2000:
        try:
            values = ast.literal_eval(quote)
        except (ValueError, SyntaxError):
            return {}
        return values if isinstance(values, dict) else {}
    return {}


def column_outcomes(field, quote):
    entry = dictionary_entry(quote)
    if entry:
        key = entry.get("column", entry.get("variable"))
        label = entry.get("outcome", entry.get("label", entry.get("description")))
        return (
            {label.strip()} if key == field and isinstance(label, str) and label.strip() else set()
        )

    f = re.escape(field)
    boundary = r"(?:^|(?<=[.;|\n]))\s*"
    label = r"(?P<label>[^.;|\n]+?)"
    terminator = r"(?=\s*(?:[.;|\n]|$))"
    patterns = (
        rf"{boundary}(?:column\s+)?`?{f}`?\s*"
        rf"(?:\||:|=|denotes\b|represents\b|stores\b|records\b|contains\b)\s*"
        rf"(?:the\s+)?{label}{terminator}",
        rf"{boundary}(?:the\s+)?{label}\s+(?:is\s+)?(?:recorded|stored|measured)\s+in\s+"
        rf"(?:the\s+)?(?:column\s+)?`?{f}`?{terminator}",
    )
    result = set()
    for pattern in patterns:
        for match in re.finditer(pattern, quote, re.I):
            text = match["label"].strip()
            units = re.search(
                rf"\s*(?:\((?P<paren>{UNIT_TOKEN})\)|\[(?P<bracket>{UNIT_TOKEN})\])$", text
            )
            if units and unit_name(units["paren"] or units["bracket"]) in {
                *FAMILY_UNITS,
                "%",
                "unitless",
            }:
                text = text[: units.start()].strip()
            if text:
                result.add(text)
    return result


def column_defines_outcome(field, outcome, quote):
    return any(
        outcome_key(label) == outcome_key(outcome) for label in column_outcomes(field, quote)
    )


def recorded_units(field, outcome, quote, allow_outcome=False):
    entry = dictionary_entry(quote)
    if entry and entry.get("column", entry.get("variable")) == field:
        value = entry.get("unit", entry.get("units"))
        return (
            {unit_name(value)}
            if isinstance(value, str) and re.fullmatch(UNIT_TOKEN, value)
            else set()
        )
    names = [field, outcome] if allow_outcome else [field]
    found = set()
    for name in {name for name in names if name}:
        key = re.escape(name)
        patterns = (
            rf"(?<!\w)`?{key}`?\s+(?:is\s+|was\s+|were\s+|are\s+)?(?:measured|recorded|stored|expressed)\s+in\s+(?P<unit>{UNIT_TOKEN})",
            rf"(?<!\w)`?{key}`?\s+(?:uses|has)\s+(?:units?\s+(?:of\s+)?)?(?P<unit>{UNIT_TOKEN})",
            rf"(?<!\w)`?{key}`?\s*(?:\[|\()(?P<unit>{UNIT_TOKEN})(?:\]|\))",
            rf"(?<!\w)`?{key}`?\s*(?:\||:|=|denotes\b|represents\b|stores\b|records\b)\s*[^.;\n|]+?\s*(?:\[|\()(?P<unit>{UNIT_TOKEN})(?:\]|\))",
            rf"(?<!\w)`?{key}`?\s*\|\s*[^|]+\|\s*(?P<unit>{UNIT_TOKEN})(?=\s*\|\s*$|\s*$)",
        )
        for pattern in patterns:
            found.update(unit_name(m["unit"]) for m in re.finditer(pattern, quote, re.I))
    return found


def fixed_unit(method):
    if method in {"share", "wilson_lower", "wilson_upper", "aggregate_share"}:
        return "%"
    if method in {"auc", "welch", "bh"}:
        return "unitless"
    if method == "count":
        return "rows"
    return None


def unit_context(method, source, target):
    source, target = unit_name(source), unit_name(target)
    expected = fixed_unit(method)
    if expected:
        if expected == "rows" and target in {"rows", "records", "observations"}:
            source = target
        elif target != expected:
            raise ValueError(f"The method reports {expected}; the published unit is {target}.")
    if source == target:
        return {"source_unit": source, "target_unit": target, "unit_factor": "1"}
    if method not in {"mean", "median", "sample_sd"}:
        raise ValueError(f"No supported unit conversion for {method} from {source} to {target}.")
    left, right = FAMILY_UNITS.get(source), FAMILY_UNITS.get(target)
    if not left or not right:
        raise ValueError(
            f"No supported equivalence between source unit {source} and published unit {target}."
        )
    if left[0] != right[0]:
        raise ValueError(
            f"Source unit {source} and published unit {target} measure different dimensions."
        )
    factor = Decimal(left[1]) / Decimal(right[1])
    return {"source_unit": source, "target_unit": target, "unit_factor": str(factor)}


def independent_unit(identifier, text):
    unit = re.escape(identifier)
    return bool(
        re.search(
            rf"(?:one|1|a single)\s+(?:independent\s+)?(?:row|record|observation|measurement)\s+(?:per|for each)\s+`?{unit}`?(?!\w)"
            rf"|\braw independent rows by\s+`?{unit}`?(?!\w)"
            rf"|\beach\s+`?{unit}`?\s+(?:contributes?|contributed|has|had|provided)\s+(?:exactly\s+)?(?:one|1|a single)\s+"
            rf"(?:independent\s+)?(?:row|record|observation|measurement)",
            text,
            re.I,
        )
    )


def scope_for(method):
    return Scope.AGGREGATE if method in {"aggregate_share", "auc"} else Scope.REPRODUCTION


def population_matches(population, text):
    # A token appearing inside a comparison or an exclusion does not establish the sample.
    population = re.sub(r"^the\s+", "", population or "", flags=re.I)
    return word_literal(population, text) and not re.search(
        rf"\b(?:except|excluding|excluded|unlike|non[- ]|not)\s+(?:the\s+)?{re.escape(population)}\b",
        text,
        re.I,
    )


def conflicting_weight_definitions(field, outcome, evidence, table, path, sheet, linked_files):
    """Surface an explicit conflicting codebook even when the proposal omits it."""
    estimand = weight_estimand(outcome)
    if not estimand:
        return []
    sources = [
        source
        for source in evidence.values()
        if source.paper_id == table.paper_id
        and not source.limitations
        and source.location.kind in {"text", "pdf", "csv", "excel"}
    ]
    dataset_citations = {
        source.file_id: source for source in sources if file_matches(path, sheet, source.content)
    }
    conflicts = []
    for source in sources:
        if source.file_id not in linked_files and source.file_id not in dataset_citations:
            continue
        if any(outcome_key(label) != estimand for label in column_outcomes(field, source.content)):
            conflicts.append(source)
    return [(source, dataset_citations.get(source.file_id)) for source in conflicts]


def resolve_binding(claim, binding, evidence, table, file_path, sheet):
    """Check the cited evidence for each requirement, independently of numeric agreement."""
    issues = []
    quotes = defaultdict(list)
    proof = binding.proof
    if not proof and binding.method_id and binding.method_quote:
        proof = [
            PlanProof(requirement=role, evidence_id=binding.method_id, quote=binding.method_quote)
            for role in PROOF_ROLES
        ]

    def issue(detail, role, cause=Abstention.MISSING):
        ids = list(dict.fromkeys([claim.source_id, *(p.evidence_id for p in quotes[role])]))
        issues.append(Limitation(cause=cause, detail=detail, evidence_ids=ids))

    for anchor in proof:
        source = evidence.get(anchor.evidence_id)
        if source and source.limitations:
            issue(
                f"The cited {anchor.requirement} fragment has unresolved extraction limitations.",
                anchor.requirement,
                Abstention.EXTRACTION,
            )
        elif (
            source
            and source.location.kind not in {"artifact", "code", "figure"}
            and source.paper_id == table.paper_id
            and anchor.quote.strip()
            and anchor.quote in source.content
        ):
            quotes[anchor.requirement].append(anchor)
        else:
            issue(
                f"The proposed {anchor.requirement} citation does not resolve to authorized text.",
                anchor.requirement,
                Abstention.AMBIGUOUS,
            )

    record = published_measurement(claim.text)
    outcome = binding.outcome or (record["outcome"] if record else "")
    context = {}
    if not (
        binding.claim_id == claim.claim_id
        and record
        and binding.method == record["method"]
        and binding.published == record["value"]
        and unit_name(binding.unit) == unit_name(record["unit"])
        and population_key(binding.population) == population_key(record["population"])
        and outcome_key(outcome) == outcome_key(record["outcome"])
        and (not claim.outcome or outcome_key(claim.outcome) == outcome_key(outcome))
        and (
            not claim.population
            or population_key(claim.population) == population_key(binding.population)
        )
        and (not claim.unit or unit_name(claim.unit) == unit_name(binding.unit))
    ):
        issue(
            "The published result does not establish the proposed outcome, statistic, population and unit together.",
            "outcome",
            Abstention.AMBIGUOUS,
        )

    def any_quote(role, test):
        return any(test(p.quote) for p in quotes[role])

    datasets = [p for p in quotes["dataset"] if file_matches(file_path, sheet, p.quote)]
    dataset_files = {evidence[p.evidence_id].file_id for p in datasets} | {table.file_id}
    if not datasets:
        issue(
            "The cited material does not link the analysis to this exact file and sheet.", "dataset"
        )
    if table.limitations:
        issue(
            "The cited table has unresolved extraction limitations.",
            "dataset",
            Abstention.EXTRACTION,
        )
    if not any_quote("method", lambda q: re.search(METHOD_TERMS[binding.method], q, re.I)):
        issue(
            "The cited method fragments do not specify the proposed statistic with its required settings.",
            "method",
        )
    if not any(
        population_matches(binding.population, p.quote) and file_matches(file_path, sheet, p.quote)
        for role in ("population", "dataset")
        for p in quotes[role]
    ):
        issue(
            "The published population is not explicitly linked to this table and sheet.",
            "population",
            Abstention.AMBIGUOUS if quotes["population"] or datasets else Abstention.MISSING,
        )
    for source, dataset_citation in conflicting_weight_definitions(
        binding.field, outcome, evidence, table, file_path, sheet, dataset_files
    ):
        if source.file_id not in dataset_files and dataset_citation:
            quotes["dataset"].append(
                PlanProof(
                    requirement="dataset",
                    evidence_id=dataset_citation.evidence_id,
                    quote=dataset_citation.content,
                )
            )
            dataset_files.add(source.file_id)
        definition = PlanProof(
            requirement="outcome", evidence_id=source.evidence_id, quote=source.content
        )
        if definition not in quotes["outcome"]:
            quotes["outcome"].append(definition)

    definitions = [
        (proof_item, label)
        for role in ("outcome", "units", "dataset", "method")
        for proof_item in quotes[role]
        if evidence[proof_item.evidence_id].file_id in dataset_files
        for label in column_outcomes(binding.field, proof_item.quote)
    ]
    conflicting = sorted(
        {label for _, label in definitions if outcome_key(label) != outcome_key(outcome)}
    )
    field_estimand = weight_estimand(binding.field)
    target_estimand = weight_estimand(outcome)
    if conflicting or (field_estimand and target_estimand and field_estimand != target_estimand):
        for proof_item, _ in definitions:
            outcome_proof = proof_item.model_copy(update={"requirement": "outcome"})
            if outcome_proof not in quotes["outcome"]:
                quotes["outcome"].append(outcome_proof)
        documented_as = ", ".join(conflicting) or field_estimand
        issue(
            f"Column {binding.field} describes {documented_as}; the published outcome is {outcome}.",
            "outcome",
            Abstention.AMBIGUOUS,
        )
    elif outcome_key(binding.field) != outcome_key(outcome) and not definitions:
        issue(
            f"The cited dictionary does not establish that column {binding.field} measures {outcome or 'the published outcome'}.",
            "outcome",
            Abstention.AMBIGUOUS,
        )
    if binding.method == "aggregate_share":
        if binding.identifier:
            issue(
                "An exhaustive aggregate partition was proposed with an individual row identifier.",
                "analysis_unit",
                Abstention.AMBIGUOUS,
            )
    elif not binding.identifier or not any_quote(
        "analysis_unit", lambda q: independent_unit(binding.identifier, q)
    ):
        issue(
            "The extracts do not establish one observation per independent unit for the cited identifier.",
            "analysis_unit",
        )
    elif binding.identifier == binding.field:
        issue(
            "The proposed outcome and independent-unit identifier are the same column.",
            "analysis_unit",
            Abstention.AMBIGUOUS,
        )
    if binding.rows <= 0 or not any_quote(
        "rows",
        lambda q: re.search(
            rf"(?<![\d.]){binding.rows}\s+(?:(?:raw|eligible|aggregate|independent|data|complete)\s+)*"
            r"(?:rows|records|observations|cases|measurements|participants)\b",
            q,
            re.I,
        ),
    ):
        issue("The supported analysis row count is unavailable.", "rows")
    if not any_quote("inclusion", lambda q: re.search(INCLUSION, q, re.I)):
        issue(
            "The extracts do not establish that the complete analyzed population is included without filtering.",
            "inclusion",
        )
    if not any_quote("missing", lambda q: re.search(NO_MISSING, q, re.I)):
        issue(
            "The extracts do not establish the absence or supported handling of missing values.",
            "missing",
        )
    if scope_for(binding.method) == Scope.REPRODUCTION and not any_quote(
        "provenance", lambda q: re.search(RAW, q, re.I)
    ):
        issue(
            "The cited material does not establish the required raw or individual-level values.",
            "provenance",
        )
    if binding.method == "auc" and not any_quote("provenance", lambda q: re.search(FIXED, q, re.I)):
        issue(
            "The cited material does not identify the predictor column as fixed, supplied scores.",
            "provenance",
        )
    if binding.method in {"ols", "welch", "auc", "aggregate_share"}:
        predictors = (
            (binding.other or "").split("+") if binding.method == "ols" else [binding.other]
        )
        if not all(any_quote("predictors", lambda q: word_literal(col, q)) for col in predictors):
            issue(
                "The additional input columns are not established by the cited analysis.",
                "predictors",
            )
    if binding.method in {"ols", "welch", "bh"}:
        contrast = (
            (binding.comparison or "").split(":")
            if binding.method == "welch"
            else [binding.comparison]
        )
        if not all(any_quote("contrast", lambda q: word_literal(value, q)) for value in contrast):
            issue(
                "The coefficient, comparison groups or target hypothesis are not established.",
                "contrast",
            )

    source_units = {
        unit
        for anchor in quotes["units"]
        if evidence[anchor.evidence_id].file_id in dataset_files
        for unit in recorded_units(
            binding.field, outcome, anchor.quote, outcome_key(binding.field) == outcome_key(outcome)
        )
    }
    if binding.method == "ols" and binding.comparison and source_units:
        predictor_units = {
            unit
            for anchor in quotes["units"]
            if evidence[anchor.evidence_id].file_id in dataset_files
            for unit in recorded_units(binding.comparison, binding.comparison, anchor.quote, True)
        }
        if not predictor_units:
            source_units = set()
        else:
            source_units = {f"{y}/{x}" for y in source_units for x in predictor_units}
    expected = fixed_unit(binding.method)
    if expected:
        source_unit = expected
    elif not source_units:
        source_unit = None
        issue(
            f"The original unit for column {binding.field} is not documented in the authorized material.",
            "units",
        )
    elif len(source_units) > 1:
        source_unit = None
        issue(
            f"The cited fragments give conflicting original units for {binding.field}: {', '.join(sorted(source_units))}.",
            "units",
            Abstention.AMBIGUOUS,
        )
    else:
        source_unit = next(iter(source_units))
    if source_unit:
        if binding.source_unit and unit_name(binding.source_unit) != source_unit:
            issue(
                f"The proposed original unit {binding.source_unit} differs from the documented unit {source_unit}.",
                "units",
                Abstention.AMBIGUOUS,
            )
        try:
            context = unit_context(binding.method, source_unit, binding.unit)
        except ValueError as error:
            issue(str(error), "units", Abstention.AMBIGUOUS)

    return issues, context, [p for anchors in quotes.values() for p in anchors]
