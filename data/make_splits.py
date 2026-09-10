"""Stratified train/dev/test split for the frozen benchmark.

benchmark.json is FROZEN and byte-untouched; its embedded `split` column is
DEPRECATED (it was a plain random split and came out unbalanced). This script
derives the authoritative assignment, written to splits.json, stratified over
the nine debtor_type x invoice_size_band cells with proportional spread over
days_overdue_band within each cell. Deterministic: seed 20260722.

Targets: test 50, dev 30, train 120. Dev is the iteration split (G3G4I2);
test stays sealed until the single pre-registered unlock.
"""
import json, math
from collections import defaultdict
import random

SEED = 20260722
rows = json.load(open("benchmark.json"))
rng = random.Random(SEED)

cells = defaultdict(list)
for r in rows:
    cells[(r["debtor_type"], r["invoice_size_band"])].append(r)

def take_stratified(pool, n, rng):
    """Sample n from pool, proportionally across days_overdue_band (largest remainder)."""
    by_band = defaultdict(list)
    for r in pool: by_band[r["days_overdue_band"]].append(r)
    quotas, rema = {}, []
    for b, lst in sorted(by_band.items()):
        exact = n * len(lst) / len(pool)
        quotas[b] = math.floor(exact); rema.append((exact - quotas[b], b))
    short = n - sum(quotas.values())
    for _, b in sorted(rema, reverse=True)[:short]: quotas[b] += 1
    picked = []
    for b, q in quotas.items():
        lst = sorted(by_band[b], key=lambda r: r["scenario_id"])
        rng.shuffle(lst); picked += lst[:min(q, len(lst))]
    # top up if a band was too small
    if len(picked) < n:
        rest = sorted((r for r in pool if r not in picked), key=lambda r: r["scenario_id"])
        rng.shuffle(rest); picked += rest[:n - len(picked)]
    return picked

# per-cell quotas summing to 50 / 30 (cells of 22-23 rows; largest remainder)
def cell_quotas(total):
    exact = [(total * len(v) / 200, k) for k, v in sorted(cells.items())]
    q = {k: math.floor(e) for e, k in exact}
    for e, k in sorted(((e - math.floor(e), k) for e, k in exact), reverse=True)[: total - sum(q.values())]:
        q[k] += 1
    return q

qt, qd = cell_quotas(50), cell_quotas(30)
split = {}
for key, pool in sorted(cells.items()):
    test = take_stratified(pool, qt[key], rng)
    for r in test: split[r["scenario_id"]] = "test"
    rest = [r for r in pool if r["scenario_id"] not in split]
    dev = take_stratified(rest, qd[key], rng)
    for r in dev: split[r["scenario_id"]] = "dev"
    for r in pool:
        split.setdefault(r["scenario_id"], "train")

json.dump({"seed": SEED, "note": "Authoritative split; benchmark.json split column is deprecated.",
           "assignment": split}, open("splits.json", "w"), indent=1)
from collections import Counter
print("totals:", Counter(split.values()))
