"""Validate the count-based intersection |(G) AND (R)| against locally intersected accession lists
for final ProteinSearch queries whose result sets both contain at most 20,000 entries."""
import time, sys
import pandas as pd, requests

S = requests.Session()
def acc(q):
    for k in range(6):
        try:
            r = S.get("https://rest.uniprot.org/uniprotkb/stream", params={"query": q, "format": "list"}, timeout=300)
            if r.status_code == 200:
                return set(r.text.split())
        except Exception:
            pass
        time.sleep(5 * (k + 1))
    return None

ps = pd.read_csv("results/proteinsearch_v2_all_attempts_scored.csv"); bench = pd.read_csv("benchmark_audited.csv")
ref = dict(zip(bench.row, bench.revised_reference)); nref = dict(zip(bench.row, bench.entries_2026_04))
fin = ps[(ps.final == True) & (ps.G > 0) & (ps.G <= 20000)].copy()
fin = fin[fin.row.map(nref) <= 20000]
pairs = fin.drop_duplicates(["query", "row"])
out = []
for q, row, g, gr in pairs[["query", "row", "G", "GR"]].itertuples(index=False):
    a, b = acc(q), acc(ref[row])
    if a is None or b is None:
        continue
    out.append(dict(row=row, query=q, G_count=g, G_list=len(a), R_count=nref[row], R_list=len(b), GR_count=gr, GR_list=len(a & b)))
    time.sleep(0.2)
V = pd.DataFrame(out)
V["match"] = (V.GR_count == V.GR_list) & (V.G_count == V.G_list) & (V.R_count == V.R_list)
V.to_csv("results/intersection_validation.csv", index=False)
print("pairs", len(V), "matches", int(V.match.sum()))
print(V[~V.match].to_string())
