from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from time import perf_counter

import numpy as np
import pandas as pd
from scipy import stats

from .contracts import CheckResult, Scope

NUMERIC = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"


def rounding_tolerance(value: str):
    decimal = Decimal(value)
    return str(Decimal(5).scaleb(decimal.as_tuple().exponent - 1))


def matches(calc: str, published: str) -> bool:
    target = Decimal(published)
    rounded = Decimal(calc).quantize(
        Decimal(1).scaleb(target.as_tuple().exponent), rounding=ROUND_HALF_UP
    )
    return rounded == target


def proportion(x, n):
    if not 0 <= x <= n or n <= 0:
        raise ValueError("count and denominator are incompatible")
    return Decimal(100) * Decimal(x) / Decimal(n)


def numeric(frame, field):
    field_values = frame[field]
    if (
        field_values.isna().any()
        or field_values.map(lambda x: isinstance(x, (bool, np.bool_))).any()
    ):
        raise ValueError("numeric variable contains missing or Boolean values")
    values = pd.to_numeric(field_values, errors="raise").to_numpy(dtype=float)
    if not np.isfinite(values).all() or len(values) == 0:
        raise ValueError("empty or non-finite numeric variable")
    return values


def binary(values):
    if not np.isin(values, [0, 1]).all():
        raise ValueError("binary outcome must be coded 0/1")
    return values


def table_consistency(frame):
    checks = []
    names = {name.casefold(): name for name in frame.columns}
    for label, lower in names.items():
        if match := re.fullmatch(r"(.+?)([_ ]lower)(.*)", label):
            upper = names.get(match[1] + match[2].replace("lower", "upper") + match[3])
            if upper is None:
                continue
            low, high = (pd.to_numeric(frame[field], errors="coerce") for field in (lower, upper))
            eligible = low.notna() & high.notna() & np.isfinite(low) & np.isfinite(high)
            invalid = eligible & (low > high)
            checks.append(
                {
                    "rule": "lower_bound_le_upper_bound",
                    "inputs": [lower, upper],
                    "rows_used": int(eligible.sum()),
                    "rows_skipped": int((~eligible).sum()),
                    "out_of_order_data_row_indices": (np.flatnonzero(invalid) + 1).tolist()[:100],
                    "out_of_order_total": int(invalid.sum()),
                    "row_indices": "one-based among data records of the cited table range",
                }
            )
    eligible_denominators = [
        name for key, name in names.items() if re.search(r"(?:^|[_ ])at[_ ]risk$", key)
    ]
    event_columns = [
        name for key, name in names.items() if re.search(r"(?:^|[_ ])(?:events|cases)$", key)
    ]
    if len(eligible_denominators) == len(event_columns) == 1:
        denominator, events = eligible_denominators[0], event_columns[0]
        count, at_risk = (
            pd.to_numeric(frame[field], errors="coerce") for field in (events, denominator)
        )
        usable = count.notna() & at_risk.notna() & np.isfinite(count) & np.isfinite(at_risk)
        valid = (
            usable
            & (count >= 0)
            & (at_risk > 0)
            & (count <= at_risk)
            & (count % 1 == 0)
            & (at_risk % 1 == 0)
        )
        ordinary_percentages = [
            {
                "data_row_index": int(i + 1),
                "percent": str(proportion(int(count.iloc[i]), int(at_risk.iloc[i]))),
            }
            for i in np.flatnonzero(valid)[:100]
        ]
        checks.append(
            {
                "rule": "candidate_events_over_at_risk_by_row",
                "inputs": [events, denominator],
                "rows_used": int(valid.sum()),
                "rows_skipped": int((~valid).sum()),
                "preview": ordinary_percentages,
                "preview_limit": 100,
                "qualification": "Exploratory row fractions from headers; groups were not pooled or aligned with a manuscript claim.",
            }
        )
    return checks


def measured(frame, plan):
    params = plan.parameters
    missing = frame.isna() | frame.eq("").fillna(False)
    if plan.method == "profile":
        return None, {
            "rows": len(frame),
            "columns": list(frame.columns),
            "missing_by_column": missing.sum().to_dict(),
            "duplicate_rows": int(frame.duplicated().sum()),
            "table_consistency": table_consistency(frame),
            "qualification": "Duplicate rows are a data property, not evidence of duplicate subjects.",
        }
    if len(frame) != params["rows"] or missing.any().any():
        raise ValueError("table does not match documented row count or no-missing requirement")
    field = params["field"]
    if plan.scope == Scope.AGGREGATE and plan.method not in {"aggregate_share", "auc"}:
        raise ValueError("unsupported aggregate method")
    if plan.method == "auc" and plan.scope != Scope.AGGREGATE:
        raise ValueError("supplied-score AUC requires aggregate recalculation scope")
    if plan.method == "aggregate_share" and plan.scope == Scope.AGGREGATE:
        numerators = numeric(frame, field)
        denominators = numeric(frame, params["other"])
        if (numerators < 0).any() or (denominators <= 0).any() or (numerators > denominators).any():
            raise ValueError("invalid counts in common row denominator")
        if not (
            np.equal(numerators, np.floor(numerators)).all()
            and np.equal(denominators, np.floor(denominators)).all()
        ):
            raise ValueError("aggregate counts must be integral")
        n, d = sum(map(int, numerators)), sum(map(int, denominators))
        return proportion(n, d), {"events": n, "observations": d, "rows": len(frame)}
    ids = frame[params["identifier"]]
    if ids.duplicated().any():
        raise ValueError("repeated unit identifiers require a grouped method")
    if frame.empty:
        raise ValueError("no observations")
    values = numeric(frame, field)
    detail = {
        "rows": len(frame),
        "unit_id": params["identifier"],
        "variable": field,
        "missing_policy": "reject",
        "filters": "all rows",
    }
    match plan.method:
        case "mean":
            value = values.mean()
        case "median":
            value = np.median(values)
        case "sample_sd":
            if len(values) < 2:
                raise ValueError("sample SD requires at least two rows")
            value = values.std(ddof=1)
        case "count":
            value = len(values)
        case "share":
            value = proportion(int(binary(values).sum()), len(values))
        case "wilson_lower" | "wilson_upper":
            ci = stats.binomtest(int(binary(values).sum()), len(values)).proportion_ci(
                confidence_level=0.95, method="wilson"
            )
            detail["interval"] = [ci.low, ci.high]
            value = 100 * (ci.low if plan.method.endswith("lower") else ci.high)
        case "ols":
            import statsmodels.api as sm

            covariates = params["other"].split("+")
            if not all(covariates) or len(set(covariates)) != len(covariates):
                raise ValueError("covariates must be distinct and nonempty")
            if field in covariates or params["identifier"] in [field, *covariates]:
                raise ValueError("outcome, unit identifier, and predictors must be distinct")
            matrix = sm.add_constant(frame[covariates].apply(pd.to_numeric), has_constant="add")
            if len(values) <= matrix.shape[1] or np.linalg.matrix_rank(matrix) != matrix.shape[1]:
                raise ValueError(
                    "OLS design is rank deficient or has no residual degrees of freedom"
                )
            model = sm.OLS(values, matrix, missing="raise").fit()
            detail.update(
                {
                    "intercept": True,
                    "covariates": covariates,
                    "coefficients": model.params.to_dict(),
                }
            )
            value = model.params[params["comparison"]]
        case "welch":
            levels = params["comparison"].split(":")
            if len(levels) != 2 or set(frame[params["other"]].astype(str)) != set(levels):
                raise ValueError("group labels do not match comparison")
            groups = [values[frame[params["other"]].astype(str) == label] for label in levels]
            if min(map(len, groups)) < 2:
                raise ValueError("Welch test requires two observations per group")
            value = stats.ttest_ind(*groups, equal_var=False, alternative="two-sided").pvalue
            detail["group_sizes"] = dict(zip(levels, map(len, groups), strict=True))
        case "bh":
            from statsmodels.stats.multitest import multipletests

            if not np.logical_and(0 <= values, values <= 1).all():
                raise ValueError("p-values outside [0,1]")
            position = np.flatnonzero(ids.astype(str) == params["comparison"])
            if len(position) != 1:
                raise ValueError("unknown target hypothesis")
            adjusted = multipletests(values, method="fdr_bh")[1]
            value = adjusted[position[0]]
        case "auc":
            from sklearn.metrics import roc_auc_score

            if len(set(binary(values))) != 2:
                raise ValueError("AUC needs both outcome classes")
            value = roc_auc_score(values, numeric(frame, params["other"]))
            detail["estimand"] = "ROC AUC for supplied scores; model fitting was not repeated"
        case _:
            raise ValueError("unsupported method")
    return value, detail


def execute(plan, assets) -> CheckResult:
    start = perf_counter()
    if plan.missing:
        return CheckResult(
            plan_id=plan.plan_id, state="blocked", tool=plan.method, reason="; ".join(plan.missing)
        )
    try:
        if plan.method == "ratio":
            value = proportion(plan.parameters["numerator"], plan.parameters["denominator"])
            detail = plan.parameters
        else:
            table_id = plan.parameters.get("table_id")
            asset_ids = [table_id] if table_id in plan.input_ids else plan.input_ids
            assets_in_plan = [assets[key] for key in asset_ids if key in assets]
            if len(assets_in_plan) != 1:
                raise ValueError("expected one complete, context-matched table")
            asset = assets_in_plan[0]
            value, detail = measured(asset.frame, plan)
        representation = None
        if value is not None:
            representation = str(value)
            if "source_unit" in plan.context:
                factor = Decimal(plan.context["unit_factor"])
                detail.update(
                    source_value=representation,
                    source_unit=plan.context["source_unit"],
                    target_unit=plan.context["target_unit"],
                    conversion_factor=str(factor),
                )
                if factor != 1:
                    representation = str(Decimal(representation) * factor)
            if not Decimal(representation).is_finite():
                raise ValueError("calculation returned a non-finite value")
        return CheckResult(
            plan_id=plan.plan_id,
            state="executed",
            tool=plan.method,
            value=representation,
            details=detail,
            elapsed_seconds=perf_counter() - start,
        )
    except (ValueError, KeyError, TypeError, ArithmeticError, InvalidOperation) as error:
        return CheckResult(
            plan_id=plan.plan_id,
            state="error",
            tool=plan.method,
            reason=str(error)[:500],
            elapsed_seconds=perf_counter() - start,
        )
