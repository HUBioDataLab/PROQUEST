"""Shared statistics for the ProteinSearch evaluation (revised prompt + base LLM).
Reads results/proteinsearch_v2_all_attempts_scored.csv (ProteinSearch, revised prompt, every attempt) and results/base_llm_scored.csv
(base LLM, single attempt). Macro averages over questions; Wilson 95% CIs for proportions."""
import pandas as pd
from statsmodels.stats.proportion import proportion_confint

NAMES = {
    "deepseek/deepseek-r1-0528": "deepseek-r1",
    "openai/gpt-5-mini": "gpt-5-mini",
    "google/gemini-3-flash-preview": "gemini-3-flash-preview",
    "meta-llama/llama-4-maverick": "llama-4-maverick",
    "mistralai/codestral-2508": "codestral",
    "mistralai/mistral-small-2603": "mistral-small",
}
IDS = {v: k for k, v in NAMES.items()}
CATS = ["simple", "complex", "curator"]


def wilson(k, n):
    lo, hi = proportion_confint(k, n, method="wilson")
    return 100 * lo, 100 * hi


def load(ps_csv="results/proteinsearch_v2_all_attempts_scored.csv", base_csv="results/base_llm_scored.csv", bench_csv="benchmark_audited.csv"):
    ps = pd.read_csv(ps_csv); base = pd.read_csv(base_csv); bench = pd.read_csv(bench_csv)
    cat = dict(zip(bench.row, bench.category))
    for d in (ps, base):
        d["category"] = d.row.map(cat)
        d["near_equiv"] = d.f1 >= 0.9
        d["name"] = d.model.map(NAMES)
    return ps, base, bench


def summary(ps, base):
    fin = ps[ps.final == True]
    first = ps[ps.attempt == 1]
    rows = []
    for m in NAMES.values():
        f = fin[fin.name == m]; a1 = first[first.name == m]; b = base[base.name == m]
        assert len(f) == 120 and len(a1) == 120 and len(b) == 120, (m, len(f), len(a1), len(b))
        r = dict(model=m, n=120)
        for lab, d in [("final", f), ("first", a1), ("base", b)]:
            e = int(d.equivalent.sum()); lo, hi = wilson(e, 120)
            r.update({f"{lab}_equiv": e, f"{lab}_equiv_pct": 100 * e / 120, f"{lab}_equiv_lo": lo, f"{lab}_equiv_hi": hi,
                      f"{lab}_near": int(d.near_equiv.sum()), f"{lab}_P": d.precision.mean(), f"{lab}_R": d.recall.mean(),
                      f"{lab}_F1": d.f1.mean(),
                      f"{lab}_accepted": int((~d.error_type.isin(["not executable", "no query"])).sum()),
                      f"{lab}_nonempty": int((~d.error_type.isin(["not executable", "no query", "empty result"])).sum())})
            for c in CATS:
                r[f"{lab}_F1_{c}"] = d[d.category == c].f1.mean()
        r["mean_attempts"] = f.attempt.mean()
        r["latency_median_s"] = ps[ps.name == m].llm_seconds.median()
        r["input_tokens_median"] = ps[ps.name == m].usage_input_tokens.median()
        rows.append(r)
    S = pd.DataFrame(rows).sort_values("final_F1", ascending=False).reset_index(drop=True)
    return S


def first_attempt_comparison(first_x_csv="results/proteinsearch_v2_first_attempt_extracted_scored.csv",
                             base_x_csv="results/base_llm_extracted_scored.csv"):
    """ProteinSearch first attempt vs base LLM (single attempt), after the same deterministic query
    extraction (first code block / inline code span, else first non-empty line) in both conditions."""
    a = pd.read_csv(first_x_csv); b = pd.read_csv(base_x_csv)
    rows = []
    for m_id, m in NAMES.items():
        for lab, d in [("ps", a[a.model == m_id]), ("base", b[b.model == m_id])]:
            assert len(d) == 120, (m, lab, len(d))
        pa, ba = a[a.model == m_id], b[b.model == m_id]
        r = dict(model=m)
        for lab, d in [("ps", pa), ("base", ba)]:
            e = int(d.equivalent.sum()); lo, hi = wilson(e, 120)
            r.update({f"{lab}_F1": d.f1.mean(), f"{lab}_equiv": e, f"{lab}_equiv_pct": 100 * e / 120,
                      f"{lab}_equiv_lo": lo, f"{lab}_equiv_hi": hi, f"{lab}_near": int((d.f1 >= 0.9).sum()),
                      f"{lab}_rejected": int((d.error_type == "not executable").sum()),
                      f"{lab}_empty": int((d.error_type == "empty result").sum())})
        rows.append(r)
    return pd.DataFrame(rows)


# OpenRouter list prices (USD per million tokens: input, output), retrieved from openrouter.ai/api/v1/models on 28.11.2026
PRICES = {"deepseek-r1": (0.50, 2.18), "gpt-5-mini": (0.25, 2.00), "gemini-3-flash-preview": (0.50, 3.00),
          "llama-4-maverick": (0.35, 1.00), "codestral": (0.30, 0.90), "mistral-small": (0.15, 0.60)}


def cost_table(ps):
    """Tokens, latency and estimated API cost of the full 120-question run (all attempts) per model."""
    rows = []
    for m in NAMES.values():
        d = ps[ps.name == m]
        tin, tout = d.usage_input_tokens.sum(), d.usage_output_tokens.sum()
        pin, pout = PRICES[m]
        rows.append(dict(model=m, attempts=len(d), input_tokens=int(tin), output_tokens=int(tout),
                         usd_total=tin / 1e6 * pin + tout / 1e6 * pout,
                         usd_per_question=(tin / 1e6 * pin + tout / 1e6 * pout) / 120,
                         latency_median_s=d.llm_seconds.median(), output_tokens_median=d.usage_output_tokens.median()))
    return pd.DataFrame(rows)


def cumulative(ps):
    out = []
    for m in NAMES.values():
        d = ps[(ps.name == m) & (ps.final == True)]
        for k in range(1, 11):
            s = d[d.attempt <= k]
            out.append(dict(model=m, k=k, equivalent=100 * s.equivalent.sum() / 120, near_equiv=100 * s.near_equiv.sum() / 120,
                            f1=s.f1.sum() / 120))
    return pd.DataFrame(out)
