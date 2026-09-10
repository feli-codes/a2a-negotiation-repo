import numpy as np, json, csv
SEED=20260528; rng=np.random.default_rng(SEED); N=200; TRAIN_FRAC=0.75
STATUTORY_RATE=11.75/100; REFERENCE_PERIOD="H1-2026"
def fixed_comp(a): return 40 if a<1000 else (70 if a<10000 else 100)
def size_band(a): return "small" if a<1000 else ("medium" if a<10000 else "large")
DEBTOR_TYPES=["cooperative","staller","distressed"]; SIZE_BANDS=["small","medium","large"]
base,extra=divmod(N,9); cell_counts={(t,b):base for t in DEBTOR_TYPES for b in SIZE_BANDS}
for cell in list(cell_counts)[:extra]: cell_counts[cell]+=1
POP_TYPE={"cooperative":0.45,"staller":0.30,"distressed":0.25}
POP_BAND={"small":0.45,"medium":0.43,"large":0.12}
LN_MU,LN_SIGMA=7.13,1.78
BAND_BOUNDS={"small":(150,999.99),"medium":(1000,9999.99),"large":(10000,75000)}
def draw_amount(band):
    lo,hi=BAND_BOUNDS[band]
    for _ in range(20000):
        x=rng.lognormal(LN_MU,LN_SIGMA)
        if lo<=x<=hi: return round(float(x),2)
    return round(float(np.clip(rng.lognormal(LN_MU,LN_SIGMA),lo,hi)),2)
OVERDUE_BANDS={"early":(1,30),"mid":(31,90),"severe":(91,365)}
OVERDUE_PROBS={"cooperative":{"early":.90,"mid":.08,"severe":.02},
 "staller":{"early":.65,"mid":.25,"severe":.10},"distressed":{"early":.62,"mid":.25,"severe":.13}}
def draw_days_overdue(dt):
    band=rng.choice(list(OVERDUE_BANDS),p=[OVERDUE_PROBS[dt][b] for b in OVERDUE_BANDS])
    lo,hi=OVERDUE_BANDS[band]; return int(rng.integers(lo,hi+1)),band
SECTORS={"construction":(.18,52.9),"manufacturing":(.18,47.7),"wholesale_retail":(.15,41.6),
 "transport_storage":(.12,43.7),"professional_scientific":(.12,35.2),"it_communications":(.10,36.6),
 "business_admin_support":(.08,47.2),"other_services":(.07,46.7)}
SEC_NAMES=list(SECTORS); SEC_W=np.array([SECTORS[s][0] for s in SEC_NAMES]); SEC_W/=SEC_W.sum()
TERMS=[30,60,90,120]; TERMS_P=[.52,.31,.12,.05]
def draw_terms(cs):
    if cs=="micro" and rng.random()<0.22: return int(rng.choice([7,14]))
    return int(rng.choice(TERMS,p=TERMS_P))
def draw_debtor_size(): return "large_corporate" if rng.random()<0.50 else "sme"
CRED_SIZES=["micro","small","medium"]; CRED_P=[.40,.40,.20]
def draw_creditor_size(): return str(rng.choice(CRED_SIZES,p=CRED_P))
ABILITY={"cooperative":["healthy"],"staller":["healthy","temporary_disruption"],
 "distressed":["serious_strain","near_insolvency"]}
def draw_ability(dt): return str(rng.choice(ABILITY[dt]))
REASON_TABLE={"cooperative":{"awaiting_own_customer":20,"admin_error":50,"approval_bottleneck":20,"other":10},
 "staller":{"deliberate_stalling":55,"dispute_over_goods":25,"awaiting_own_customer":15,"other":5},
 "distressed":{"cashflow_shortage":70,"dispute_over_goods":5,"awaiting_own_customer":20,"other":5}}
def draw_reason(dt):
    d=REASON_TABLE[dt]; k=list(d); p=np.array([d[x] for x in k],float); p/=p.sum()
    return str(rng.choice(k,p=p))
RESERVATION={"cooperative":(14,45),"staller":(60,180),"distressed":(90,270)}
def draw_hidden(dt):
    lo,hi=RESERVATION[dt]; return int(rng.integers(0,15)),int(rng.integers(lo,hi+1))
rows=[]; i=0
for (dtype,band) in [(t,b) for t in DEBTOR_TYPES for b in SIZE_BANDS]:
    for _ in range(cell_counts[(dtype,band)]):
        i+=1; amount=draw_amount(band); assert size_band(amount)==band
        days_overdue,ob=draw_days_overdue(dtype); cs=draw_creditor_size(); terms=draw_terms(cs)
        accrued=round(amount*STATUTORY_RATE*days_overdue/365,2); fc=fixed_comp(amount)
        tgt,resv=draw_hidden(dtype); pop_w=(POP_TYPE[dtype]*POP_BAND[band])/(1/9)
        rows.append({"scenario_id":f"ukb2b_{i:03d}","split":"","currency":"GBP",
         "reference_period":REFERENCE_PERIOD,"debtor_type":dtype,"invoice_size_band":band,
         "invoice_amount_gbp":amount,"days_overdue":days_overdue,"days_overdue_band":ob,
         "sector":str(rng.choice(SEC_NAMES,p=SEC_W)),"payment_terms_days":terms,
         "debtor_size":draw_debtor_size(),"creditor_sme_size":cs,
         "debtor_ability_to_pay":draw_ability(dtype),"reason_for_delay":draw_reason(dtype),
         "statutory_interest_rate_pct":11.75,"applicable_fixed_compensation_gbp":fc,
         "statutory_interest_accrued_gbp":accrued,"chip_value_gbp":round(accrued+fc,2),
         "creditor_target_days":tgt,"debtor_reservation_days":resv,
         "population_weight":round(pop_w,4)})
rng.shuffle(rows)
for j,r in enumerate(rows,1):
    r["scenario_id"]=f"ukb2b_{j:03d}"; r["split"]="train" if j<=round(N*TRAIN_FRAC) else "test"
json.dump(rows,open("/home/claude/benchmark.json","w"),indent=2)
with open("/home/claude/benchmark.csv","w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(f"Wrote {len(rows)} rows.")
