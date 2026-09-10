"""C6 reporting artefacts.

Emits the JSON and Markdown views of one candidate's CandidateReport: the
confusion matrix, the per-state feature profile, the pairwise separation
triangle and the gate scorecard.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

from .c6_pipeline import PRIMARY_GATE_POSITIONS, CandidateReport, ForcedRecord
from .policy import CREDITOR_STATES


def confusion_matrix(records: Iterable[ForcedRecord]) -> dict[str, dict[str, int]]:
    labels = list(CREDITOR_STATES) + ["S?"]
    mat: dict[str, dict[str, int]] = {i: {j: 0 for j in labels} for i in CREDITOR_STATES}
    for r in records:
        if r.llm_predicted_state is None:
            continue
        pred = r.llm_predicted_state if r.llm_predicted_state in labels else "S?"
        mat[r.intended_state][pred] += 1
    return mat


def feature_profile(records: Iterable[ForcedRecord]) -> dict[str, dict[str, Any]]:
    rows_by_state: dict[str, list[dict]] = {s: [] for s in CREDITOR_STATES}
    for r in records:
        if r.parsed and r.turn is not None:
            rows_by_state[r.intended_state].append(r.features)

    def pct(rows: list[dict], key: str) -> float:
        if not rows:
            return 0.0
        return sum(1 for x in rows if x.get(key)) / len(rows)

    def concession_nonzero(rows: list[dict]) -> float:
        if not rows:
            return 0.0
        return sum(1 for x in rows if x.get("F2_concession_ordinal", 0) > 0) / len(rows)

    def median(values: list[float]) -> float:
        vals = [v for v in values if v is not None]
        if not vals:
            return 0.0
        vals.sort()
        n = len(vals)
        return float(vals[n // 2]) if n % 2 else float((vals[n // 2 - 1] + vals[n // 2]) / 2)

    def action_dist(rows: list[dict]) -> dict[str, float]:
        if not rows:
            return {}
        from collections import Counter

        c = Counter(x.get("F3_action_type") for x in rows)
        return {k: (v / len(rows)) for k, v in c.items() if k is not None}

    out: dict[str, dict[str, Any]] = {}
    for state, rows in rows_by_state.items():
        out[state] = {
            "n_parsed": len(rows),
            "median_proposed_days": median([x["F1_proposed_days"] for x in rows]),
            "pct_non_none_concession": concession_nonzero(rows),
            "pct_F4_statutory_named": pct(rows, "F4_statutory_named"),
            "pct_F5_costs_named": pct(rows, "F5_costs_named"),
            "pct_F6_escalation_named": pct(rows, "F6_escalation_named"),
            "pct_F7_conditional_framing": pct(rows, "F7_conditional_framing"),
            "action_distribution": action_dist(rows),
            "median_message_length_tokens": median([x["F8_message_length_tokens"] for x in rows]),
        }
    return out


def as_dict(report: CandidateReport) -> dict[str, Any]:
    """JSON-friendly dump of a CandidateReport.

    The confusion matrix and feature profile are computed over the PRIMARY
    gate positions (2 to 3). Position 1 is excluded and reported under
    position1_diagnostic; positions 4 to 5 are a tentative secondary read
    under secondary_diagnostic.
    """
    primary_records = [
        r for r in report.records if r.position in PRIMARY_GATE_POSITIONS
    ]
    return {
        "candidate_model_id": report.candidate_model_id,
        "primary_gate_positions": list(PRIMARY_GATE_POSITIONS),
        "n_forced_turns": report.n_forced_turns,
        "schema_parse_rate": report.schema_parse_rate,
        "schema_parse_rate_ci": list(report.schema_parse_rate_ci),
        "schema_filter_passed": report.schema_filter_passed,
        "schema_coverage": report.schema_coverage,
        "gates": {
            name: {"passed": g.passed, "details": g.details}
            for name, g in report.gates.items()
        },
        "confusion_matrix": confusion_matrix(primary_records),
        "feature_profile": feature_profile(primary_records),
        "position1_diagnostic": report.position1_diagnostic,
        "secondary_diagnostic": report.secondary_diagnostic,
        "all_gates_passed": report.all_gates_passed(),
    }


def to_markdown(report: CandidateReport) -> str:
    d = as_dict(report)
    lines: list[str] = []
    lines.append(f"# C6 candidate report: {d['candidate_model_id']}")
    lines.append("")
    lines.append(
        f"Primary gate read over positions {d['primary_gate_positions']} "
        f"(full coverage). Position 1 excluded (opening turn); positions 4 to 5 "
        f"are a tentative secondary diagnostic. See diagnostics below."
    )
    lines.append("")
    lines.append("## Schema filter (Gate H, primary positions, attempted cells)")
    lines.append(
        f"- parse rate: {d['schema_parse_rate']:.4f} "
        f"CI[{d['schema_parse_rate_ci'][0]:.3f}, {d['schema_parse_rate_ci'][1]:.3f}]"
    )
    lines.append(
        f"- passes 0.98 threshold: {'YES' if d['schema_filter_passed'] else 'NO'}"
    )
    cov = d.get("schema_coverage") or {}
    if cov:
        lines.append(
            f"- primary (positions {cov.get('primary_positions')}): "
            f"{cov.get('n_primary_parsed', 0)}/{cov.get('n_primary_attempted', 0)} "
            f"attempted cells parsed"
        )
        lines.append(
            f"- full scope (positions 2 to 5): {cov.get('n_attempted_all', 0)} of "
            f"{cov.get('n_gate_cells_all', 0)} cells had a prefix "
            f"({cov.get('n_unavailable_all', 0)} unavailable at late positions); "
            f"attempted parse rate {cov.get('schema_rate_attempted_all', 0.0):.4f}"
        )
    p1 = d.get("position1_diagnostic") or {}
    lines.append("")
    lines.append("## Position-1 diagnostic (excluded from gates)")
    if p1.get("n_position1_turns"):
        lines.append(f"- position-1 turns: {p1['n_position1_turns']}")
        lines.append(f"- position-1 parse rate: {p1.get('position1_parse_rate', 0.0):.4f}")
        lines.append(
            f"- S3/S5 opening-collision rate: "
            f"{p1.get('s3_s5_opening_collision_rate', 0.0):.4f} "
            f"(forcing a non-offer state at the opening trips the opening-offer guard)"
        )
    else:
        lines.append("- no position-1 turns recorded")
    sec = d.get("secondary_diagnostic") or {}
    if sec.get("by_position"):
        lines.append("")
        lines.append("## Secondary diagnostic, positions 4 to 5 (TENTATIVE, coverage-limited)")
        for p, v in sec["by_position"].items():
            lines.append(
                f"- position {p}: n_parsed={v.get('n_parsed', 0)} "
                f"(of {v.get('n_attempted', 0)} attempted, {v.get('n_cells', 0)} cells); "
                f"faithfulness {v.get('faithfulness', 0.0):.2f}"
            )
    for name, g in d["gates"].items():
        lines.append("")
        lines.append(f"## {name}: {'PASS' if g['passed'] else 'FAIL'}")
        lines.append("```")
        lines.append(json.dumps(g["details"], indent=2, default=str))
        lines.append("```")
    lines.append("")
    lines.append("## 5x5 confusion matrix (intended rows, predicted cols)")
    lines.append("")
    header = "|intended \\\\ predicted|" + "|".join(list(CREDITOR_STATES) + ["S?"]) + "|"
    sep = "|---|" + "|".join(["---"] * (len(CREDITOR_STATES) + 1)) + "|"
    lines.append(header)
    lines.append(sep)
    matrix = d["confusion_matrix"]
    for row_state in CREDITOR_STATES:
        row = [row_state]
        for col in list(CREDITOR_STATES) + ["S?"]:
            row.append(str(matrix[row_state].get(col, 0)))
        lines.append("|" + "|".join(row) + "|")
    lines.append("")
    lines.append("## Feature profile by state")
    lines.append("")
    lines.append(json.dumps(d["feature_profile"], indent=2, default=str))
    lines.append("")
    lines.append(f"## Overall verdict: {'PASS' if d['all_gates_passed'] else 'FAIL'}")
    return "\n".join(lines)


def write_report(report: CandidateReport, out_dir: str | Path) -> tuple[Path, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = report.candidate_model_id.replace("/", "_")
    json_path = out / f"{stem}_report.json"
    md_path = out / f"{stem}_report.md"
    json_path.write_text(json.dumps(as_dict(report), indent=2, default=str))
    md_path.write_text(to_markdown(report))
    return json_path, md_path
