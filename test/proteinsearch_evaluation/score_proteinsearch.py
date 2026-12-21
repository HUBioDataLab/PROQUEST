"""Strict scoring of generated UniProt queries against the audited reference queries.

For a generated query G and reference R, three counts are obtained from the UniProt REST API without
downloading entries: |G| and |R| (total hit counts) and |G n R| (total hit count of "(G) AND (R)").
  precision = |G n R| / |G|, recall = |G n R| / |R|, F1 = harmonic mean;
  equivalent = identical result sets (|G| = |R| = |G n R|); near-equivalent = F1 >= 0.9.
Queries that are rejected by UniProt or return no entries score 0. For questions whose reference selects
isoform records (is_isoform:true), the intersection is computed from downloaded accession lists, because
isoform records inherit gene/organism annotations of their parent entry.
Averages are macro averages over questions (each question has equal weight).

Usage: python score_proteinsearch.py benchmark_audited.csv attempts.jsonl [more.jsonl ...] > scored.csv
"""
import json, sys, time
import pandas as pd
import requests

API = "https://rest.uniprot.org/uniprotkb"
_cache, _acc = {}, {}
S = requests.Session()


def count(q):
    if q in _cache:
        return _cache[q]
    for k in range(8):
        try:
            r = S.get(f"{API}/search", params={"query": q, "size": 0, "format": "json"}, timeout=90)
        except Exception:
            time.sleep(5); continue
        if r.status_code == 200:
            _cache[q] = int(r.headers["X-Total-Results"]); return _cache[q]
        if r.status_code == 400:
            _cache[q] = None; return None
        time.sleep(float(r.headers.get("Retry-After", 5)) + 3 * k)
    raise RuntimeError(f"UniProt unavailable for query {q!r}")


def accessions(q):
    if q not in _acc:
        r = S.get(f"{API}/stream", params={"query": q, "format": "list"}, timeout=300); r.raise_for_status()
        _acc[q] = set(r.text.split())
    return _acc[q]


def score(G, R):
    nR = count(R)
    zero = dict(precision=0.0, recall=0.0, f1=0.0, equivalent=False)
    if not G:
        return dict(G=None, GR=None, error_type="no query", **zero)
    nG = count(G)
    if nG is None:
        return dict(G=None, GR=None, error_type="not executable", **zero)
    if nG == 0:
        return dict(G=0, GR=0, error_type="empty result", **zero)
    if "is_isoform:true" in R:
        a, b = accessions(G), accessions(R); nG, nR, gr = len(a), len(b), len(a & b)
    else:
        gr = count(f"({G}) AND ({R})")
    p, rc = gr / nG, gr / nR
    f = 0.0 if gr == 0 else 2 * p * rc / (p + rc)
    et = ("equivalent" if gr == nG == nR else "disjoint" if gr == 0 else "too broad" if rc == 1
          else "too narrow" if p == 1 else "partial overlap")
    return dict(G=nG, GR=gr, precision=p, recall=rc, f1=f, equivalent=et == "equivalent", error_type=et)


if __name__ == "__main__":
    bench = pd.read_csv(sys.argv[1]).set_index("row")
    rows = []
    for fn in sys.argv[2:]:
        for line in open(fn):
            d = json.loads(line)
            q = d.get("query") if isinstance(d.get("query"), str) else None
            d.update(score(q.strip() if q else None, bench.loc[d["row"], "revised_reference"]))
            rows.append(d)
    pd.DataFrame(rows).to_csv(sys.stdout, index=False)
