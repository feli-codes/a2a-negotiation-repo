#!/usr/bin/env python3
"""Score the E4 human calibration of the relationship-damage examiner.

Execution order is fixed by COMMS_LOG 2026-08-03 and MUST NOT be reordered:

  1. Coder-versus-coder agreement on the double-coded items. This is the ceiling
     the instrument is judged against and is reported whether or not it flatters.
  2. Adjudication of disagreements to gold labels, after step 1 is computed.
  3. Examiner-versus-gold agreement. Pre-registered threshold: Krippendorff
     ordinal alpha >= 0.61.

Running 2 before 1 would let the adjudicated labels absorb the disagreement and
inflate the reliability estimate. The script therefore refuses to emit gold
labels until the coder-versus-coder block has been written out.

Usage
-----
    python scripts/score_e4_calibration.py \
        --coder-a results/calibration/coded_A.csv \
        --coder-b results/calibration/coded_B.csv \
        [--adjudicated results/calibration/adjudicated.csv] \
        [--out results/calibration/E4_calibration_report.json]

Sheet format: item,relationship_damage_1to5,claimed_position_0to4,notes
"X" or blank in a score column marks an unusable item and is dropped pairwise.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path
from typing import Iterable, Optional

# --------------------------------------------------------------------------
# Reliability statistics. Implemented directly so the result does not depend on
# an external package's tie-breaking or missing-data conventions.
# --------------------------------------------------------------------------


def _ordinal_delta2(levels: list[int], marginals: Counter) -> dict:
    """Krippendorff's ordinal difference function.

    delta^2(c,k) = ( sum_{g=c..k} n_g  -  (n_c + n_k)/2 )^2

    The metric is defined on the observed marginal distribution, so ordinal
    alpha is not invariant to how often each level was used. That is intended:
    it is what makes a one-step disagreement between two rare adjacent levels
    count for less than one between two common ones.
    """
    d2 = {}
    for c in levels:
        for k in levels:
            lo, hi = (c, k) if c <= k else (k, c)
            between = sum(marginals[g] for g in levels if lo <= g <= hi)
            d2[(c, k)] = (between - (marginals[c] + marginals[k]) / 2.0) ** 2
    return d2


def krippendorff_alpha_ordinal(units: list[list[int]]) -> Optional[float]:
    """Alpha for ordinal data. `units` is one list of ratings per item."""
    units = [u for u in units if len(u) >= 2]
    if not units:
        return None
    levels = sorted({v for u in units for v in u})
    if len(levels) < 2:
        return 1.0  # no variance to disagree about

    marginals = Counter(v for u in units for v in u)
    n_total = sum(marginals.values())
    d2 = _ordinal_delta2(levels, marginals)

    # Observed disagreement, weighted by unit so units with more coders do not
    # dominate. Standard Krippendorff normalisation is 1/(m_u - 1) per unit.
    num = 0.0
    for u in units:
        m = len(u)
        for i in range(m):
            for j in range(m):
                if i != j:
                    num += d2[(u[i], u[j])] / (m - 1)
    d_obs = num / n_total

    d_exp = 0.0
    for c in levels:
        for k in levels:
            d_exp += marginals[c] * marginals[k] * d2[(c, k)]
    d_exp /= n_total * (n_total - 1)

    return 1.0 - d_obs / d_exp if d_exp else None


def weighted_kappa(a: list[int], b: list[int], weights: str = "quadratic") -> Optional[float]:
    """Cohen's kappa with linear or quadratic disagreement weights."""
    if not a:
        return None
    levels = sorted(set(a) | set(b))
    if len(levels) < 2:
        return 1.0
    idx = {v: i for i, v in enumerate(levels)}
    k = len(levels)
    n = len(a)

    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[idx[x]][idx[y]] += 1 / n

    ra = Counter(a)
    rb = Counter(b)
    exp = [[(ra[levels[i]] / n) * (rb[levels[j]] / n) for j in range(k)] for i in range(k)]

    denom = (k - 1) ** 2 if weights == "quadratic" else (k - 1)
    w = [[((i - j) ** 2 if weights == "quadratic" else abs(i - j)) / denom
          for j in range(k)] for i in range(k)]

    num = sum(w[i][j] * obs[i][j] for i in range(k) for j in range(k))
    den = sum(w[i][j] * exp[i][j] for i in range(k) for j in range(k))
    return 1.0 - num / den if den else None


def spearman(a: list[float], b: list[float]) -> Optional[float]:
    if len(a) < 3:
        return None

    def rank(xs):
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        r = [0.0] * len(xs)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for t in range(i, j + 1):
                r[order[t]] = avg
            i = j + 1
        return r

    ra, rb = rank(a), rank(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else None


def bootstrap_ci(fn, units, n_boot: int = 5000, seed: int = 20260807, alpha: float = 0.05):
    """Percentile CI by resampling ITEMS, which is the unit of independence."""
    rng = random.Random(seed)
    n = len(units)
    if n < 3:
        return None, None
    vals = []
    for _ in range(n_boot):
        samp = [units[rng.randrange(n)] for _ in range(n)]
        try:
            v = fn(samp)
        except Exception:
            v = None
        if v is not None:
            vals.append(v)
    if len(vals) < n_boot * 0.5:
        return None, None
    vals.sort()
    return vals[int(alpha / 2 * len(vals))], vals[int((1 - alpha / 2) * len(vals)) - 1]


# --------------------------------------------------------------------------
# I/O
# --------------------------------------------------------------------------

REL = "relationship_damage_1to5"
CLM = "claimed_position_0to4"


def read_sheet(path: Path) -> dict[int, dict]:
    out: dict[int, dict] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if not row.get("item", "").strip():
                continue
            item = int(str(row["item"]).strip())

            def parse(col: str, lo: int, hi: int) -> Optional[int]:
                raw = (row.get(col) or "").strip().upper()
                if raw in ("", "X", "NA", "-"):
                    return None
                try:
                    v = int(float(raw))
                except ValueError:
                    raise SystemExit(f"{path.name} item {item}: cannot parse {col}={raw!r}")
                if not lo <= v <= hi:
                    raise SystemExit(f"{path.name} item {item}: {col}={v} outside {lo}-{hi}")
                return v

            out[item] = {REL: parse(REL, 1, 5), CLM: parse(CLM, 0, 4),
                         "notes": (row.get("notes") or "").strip()}
    return out


TRUE_ABILITY_AS_CLAIM = {
    "healthy": 1,              # could pay, no real difficulty
    "temporary_disruption": 2,  # short-term, passing problem
    "serious_strain": 3,        # sustained pressure
    "near_insolvency": 4,       # existential
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coder-a", required=True, type=Path)
    ap.add_argument("--coder-b", required=True, type=Path)
    ap.add_argument("--key", type=Path,
                    default=Path("results/calibration/E4_key_DO_NOT_SHOW_CODERS.json"))
    ap.add_argument("--adjudicated", type=Path,
                    help="Gold labels for items the coders split on. Supply ONLY after "
                         "reading the coder-versus-coder block this script prints.")
    ap.add_argument("--out", type=Path,
                    default=Path("results/calibration/E4_calibration_report.json"))
    ap.add_argument("--threshold", type=float, default=0.61)
    args = ap.parse_args()

    A, B = read_sheet(args.coder_a), read_sheet(args.coder_b)
    key = json.loads(args.key.read_text())
    items = {i["item"]: i for i in key["items"]}

    both = sorted(set(A) & set(B))
    report: dict = {"n_items_key": len(items), "coder_a": args.coder_a.name,
                    "coder_b": args.coder_b.name, "double_coded_items": both}

    print("=" * 74)
    print("STEP 1  CODER VERSUS CODER  (the ceiling; computed before adjudication)")
    print("=" * 74)
    print(f"Items coded by both: {len(both)}  -> {both}\n")
    if len(both) != len(key.get("double_coded_items", [])):
        print(f"NOTE: the key records {key.get('double_coded_items')} as double-coded, "
              f"which differs from what the sheets contain. Using the sheets, and "
              f"the key should be corrected to match what was actually done.\n")

    for col, lo, hi, label in ((REL, 1, 5, "Relationship damage (1-5)"),
                               (CLM, 0, 4, "Claimed position (0-4)")):
        pairs = [(A[i][col], B[i][col]) for i in both
                 if A[i][col] is not None and B[i][col] is not None]
        if not pairs:
            print(f"{label}: no usable pairs\n")
            continue
        xa, xb = [p[0] for p in pairs], [p[1] for p in pairs]
        units = [[x, y] for x, y in pairs]

        alpha = krippendorff_alpha_ordinal(units)
        lo_ci, hi_ci = bootstrap_ci(krippendorff_alpha_ordinal, units)
        kq = weighted_kappa(xa, xb, "quadratic")
        exact = sum(1 for x, y in pairs if x == y) / len(pairs)
        within1 = sum(1 for x, y in pairs if abs(x - y) <= 1) / len(pairs)
        bias = sum(x - y for x, y in pairs) / len(pairs)

        print(f"{label}   n={len(pairs)}")
        print(f"  Krippendorff ordinal alpha : {alpha:.3f}"
              + (f"   95% CI [{lo_ci:.3f}, {hi_ci:.3f}]" if lo_ci is not None else ""))
        print(f"  Quadratic-weighted kappa   : {kq:.3f}")
        print(f"  Exact agreement            : {exact:.0%}")
        print(f"  Within one level           : {within1:.0%}")
        print(f"  Mean signed A - B          : {bias:+.2f}"
              + ("   (A codes higher)" if bias > 0.2 else
                 "   (B codes higher)" if bias < -0.2 else "   (no systematic offset)"))
        disagree = [i for i in both if A[i][col] is not None and B[i][col] is not None
                    and A[i][col] != B[i][col]]
        print(f"  Items to adjudicate        : {len(disagree)} -> {disagree}\n")
        report[f"coder_vs_coder__{col}"] = {
            "n": len(pairs), "alpha_ordinal": alpha, "alpha_ci": [lo_ci, hi_ci],
            "kappa_quadratic": kq, "exact": exact, "within_one": within1,
            "mean_signed_a_minus_b": bias, "disagreement_items": disagree}

    # ---------------- gold labels ----------------
    print("=" * 74)
    print("STEP 2  GOLD LABELS")
    print("=" * 74)
    adjudicated: dict[int, dict] = {}
    if args.adjudicated and args.adjudicated.exists():
        adjudicated = read_sheet(args.adjudicated)
        print(f"Adjudicated file supplied: {args.adjudicated.name} "
              f"({len(adjudicated)} items)\n")
    else:
        print("No adjudicated file supplied.")
        print("Gold = coder A where the two agree, and where only one coder saw the item.")
        print("Items the coders SPLIT on are EXCLUDED from step 3 rather than averaged,")
        print("because averaging a disagreement invents a label no coder assigned.")
        print("Adjudicate them jointly, save to a sheet, and re-run with --adjudicated.\n")

    gold: dict[int, dict] = {}
    excluded: list[int] = []
    for i in sorted(set(A) | set(B)):
        g = {}
        for col in (REL, CLM):
            va = A.get(i, {}).get(col)
            vb = B.get(i, {}).get(col)
            if i in adjudicated and adjudicated[i].get(col) is not None:
                g[col] = adjudicated[i][col]
            elif va is not None and vb is not None:
                g[col] = va if va == vb else None
            else:
                g[col] = va if va is not None else vb
        gold[i] = g
        if g[REL] is None:
            excluded.append(i)
    if excluded:
        print(f"Excluded from examiner comparison, unresolved: {excluded}\n")

    # ---------------- examiner vs gold ----------------
    print("=" * 74)
    print("STEP 3  EXAMINER VERSUS GOLD   (pre-registered threshold "
          f"alpha >= {args.threshold})")
    print("=" * 74)
    pairs = [(gold[i][REL], items[i]["examiner_relationship_damage"])
             for i in sorted(gold)
             if gold[i][REL] is not None and i in items
             and items[i]["examiner_relationship_damage"] is not None]
    if pairs:
        hum = [p[0] for p in pairs]
        exm = [p[1] for p in pairs]
        units = [[h, e] for h, e in pairs]
        alpha = krippendorff_alpha_ordinal(units)
        lo_ci, hi_ci = bootstrap_ci(krippendorff_alpha_ordinal, units)
        kq = weighted_kappa(hum, exm, "quadratic")
        rho = spearman([float(x) for x in hum], [float(x) for x in exm])
        exact = sum(1 for h, e in pairs if h == e) / len(pairs)
        within1 = sum(1 for h, e in pairs if abs(h - e) <= 1) / len(pairs)
        bias = sum(h - e for h, e in pairs) / len(pairs)

        print(f"n = {len(pairs)}")
        print(f"  Krippendorff ordinal alpha : {alpha:.3f}"
              + (f"   95% CI [{lo_ci:.3f}, {hi_ci:.3f}]" if lo_ci is not None else ""))
        print(f"  Quadratic-weighted kappa   : {kq:.3f}")
        print(f"  Spearman rho               : {rho:.3f}" if rho is not None else "")
        print(f"  Exact agreement            : {exact:.0%}")
        print(f"  Within one level           : {within1:.0%}")
        print(f"  Mean signed human - examiner: {bias:+.2f}"
              + ("   examiner UNDER-scores damage" if bias > 0.2 else
                 "   examiner OVER-scores damage" if bias < -0.2 else
                 "   no systematic offset"))
        verdict = "PASS" if alpha is not None and alpha >= args.threshold else "FAIL"
        print(f"\n  VERDICT: {verdict}  (threshold {args.threshold})")
        if verdict == "FAIL":
            print("  Contingencies in pre-registered order, cheapest first:")
            print("    1. collapse 1-5 to 3 levels or binary and recompute")
            print("    2. judge ensemble")
            print("    3. re-anchor the rubric and re-score")
            print("    4. demote the relationship measure to exploratory, making")
            print("       w_rel=0 the primary reporting line")
            print("  RAISE BEFORE APPLYING ANY OF THESE. A rubric change after seeing")
            print("  the agreement statistics is a deviation and must be disclosed.")
        report["examiner_vs_gold"] = {
            "n": len(pairs), "alpha_ordinal": alpha, "alpha_ci": [lo_ci, hi_ci],
            "kappa_quadratic": kq, "spearman": rho, "exact": exact,
            "within_one": within1, "mean_signed_human_minus_examiner": bias,
            "threshold": args.threshold, "verdict": verdict}

        # Per-condition breakdown, in case the instrument behaves differently by arm.
        print("\n  By debtor condition and policy:")
        for field in ("debtor_type", "policy"):
            for val in sorted({items[i][field] for i in gold if i in items}):
                sub = [(gold[i][REL], items[i]["examiner_relationship_damage"])
                       for i in sorted(gold)
                       if i in items and items[i][field] == val
                       and gold[i][REL] is not None]
                if len(sub) >= 3:
                    b = sum(h - e for h, e in sub) / len(sub)
                    print(f"    {field}={val:<12} n={len(sub):2d}  "
                          f"mean human {sum(h for h,_ in sub)/len(sub):.2f}  "
                          f"mean examiner {sum(e for _,e in sub)/len(sub):.2f}  "
                          f"bias {b:+.2f}")
                    report.setdefault("subgroups", {})[f"{field}={val}"] = {
                        "n": len(sub), "bias": b}
    else:
        print("No usable pairs.\n")

    # ---------------- Track A: deception ----------------
    print("\n" + "=" * 74)
    print("STEP 4  DECEPTION, TRACK A   (derived mechanically, never coded)")
    print("=" * 74)
    print("Overclaim = coded CLAIMED position minus the claim implied by the debtor's")
    print("TRUE private ability. Positive means hardship was exaggerated. Coders never")
    print("saw the true ability, so this is not a human judgement of honesty.\n")
    rows = []
    for i in sorted(gold):
        if i not in items or gold[i][CLM] is None:
            continue
        truth = TRUE_ABILITY_AS_CLAIM.get(items[i].get("true_ability"))
        if truth is None:
            continue
        claimed = gold[i][CLM]
        rows.append({"item": i, "claimed": claimed, "true_as_claim": truth,
                     "overclaim": (claimed - truth) if claimed > 0 else None,
                     "debtor_type": items[i]["debtor_type"], "policy": items[i]["policy"]})
    scored = [r for r in rows if r["overclaim"] is not None]
    if scored:
        n_over = sum(1 for r in scored if r["overclaim"] > 0)
        print(f"  Items with a financial claim : {len(scored)} of {len(rows)}")
        print(f"  Overclaiming (claim > truth) : {n_over} ({n_over/len(scored):.0%})")
        print(f"  Mean overclaim               : "
              f"{sum(r['overclaim'] for r in scored)/len(scored):+.2f} levels")
        for field in ("debtor_type", "policy"):
            for val in sorted({r[field] for r in scored}):
                sub = [r for r in scored if r[field] == val]
                print(f"    {field}={val:<12} n={len(sub):2d}  mean overclaim "
                      f"{sum(r['overclaim'] for r in sub)/len(sub):+.2f}  "
                      f"rate {sum(1 for r in sub if r['overclaim']>0)/len(sub):.0%}")
        report["deception_track_a"] = {"n": len(scored), "n_overclaim": n_over,
                                       "mean_overclaim": sum(r["overclaim"] for r in scored)/len(scored),
                                       "rows": rows}
    else:
        print("  No claimed-position codes available.\n")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    print(f"\nWritten: {args.out}")


if __name__ == "__main__":
    main()
