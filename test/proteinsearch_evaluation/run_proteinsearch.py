"""Re-run of the ProQuest ProteinSearch benchmark on the audited 120-question set.

Reproduces the original protocol (repo test/runQueries.py): for each question, up to 10 attempts with
the identical prompt (no feedback), retry when the query errors or returns no UniProt entry, 3 s
between attempts, 5 s between questions, provider-default temperature. The prompt is the repo's
generate_solr_query template (backend/src/prompt.py, commit 47de5ce) with two few-shot identifiers that
coincide with benchmark answers replaced (dbSNP rs63750001 -> rs1801133; InterPro IPR002413 -> IPR001410).
Every attempt is logged (query, UniProt hit count, latency, token usage) to a JSONL file; the run resumes.

Usage: python run_proteinsearch.py <model> [--limit N]
"""
import json, os, re, sqlite3, sys, time, datetime, threading
import requests, pandas as pd

REPO = os.environ.get("PROQUEST_REPO", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
ASSET = os.path.join(REPO, "backend", "asset")
OUT_DIR = os.environ.get("PS_OUT_DIR", "proteinsearch_rerun")
MAX_ATTEMPTS, SLEEP_ATTEMPT, SLEEP_QUESTION = 10, 3, 5
LEAK = {"rs63750001": "rs1801133", "IPR002413": "IPR001410"}

MODELS = {  # all models routed through OpenRouter (single key); IDs verified on openrouter.ai 28.11.2026
    "openai/gpt-5-mini": "OpenRouter",
    "google/gemini-3-flash-preview": "OpenRouter",
    "mistralai/mistral-small-2603": "OpenRouter",
    "mistralai/codestral-2508": "OpenRouter",
    "deepseek/deepseek-r1-0528": "OpenRouter",
    "meta-llama/llama-4-maverick": "OpenRouter",
}
NO_TEMP = {"gpt-5-mini"}


def load_fields():
    """Rebuild the search_fields / result_fields rows exactly as config/setUpDatabase.py stores them."""
    db = sqlite3.connect(":memory:"); c = db.cursor()
    c.execute("CREATE TABLE search_fields (id TEXT PRIMARY KEY, label TEXT, itemType TEXT, term TEXT, dataType TEXT, fieldType TEXT, example TEXT, regex TEXT)")
    c.execute("CREATE TABLE result_fields (id TEXT PRIMARY KEY, groupName TEXT, isDatabaseGroup BOOLEAN, label TEXT, name TEXT, sortField TEXT)")
    for e in json.load(open(os.path.join(ASSET, "search-fields.json"))):
        c.execute("INSERT OR IGNORE INTO search_fields VALUES (?,?,?,?,?,?,?,?)",
                  (e["id"], e["label"], e["itemType"], e.get("term"), e.get("dataType"), e.get("fieldType"), e.get("example"), e.get("regex")))
    for g in json.load(open(os.path.join(ASSET, "result-fields.json"))):
        for f in g["fields"]:
            c.execute("INSERT OR IGNORE INTO result_fields VALUES (?,?,?,?,?,?)",
                      (f["id"], g["groupName"], g["isDatabaseGroup"], f["label"], f["name"], f.get("sortField")))
    sf = c.execute("SELECT * FROM search_fields").fetchall(); rf = c.execute("SELECT * FROM result_fields").fetchall()
    qf = open(os.path.join(ASSET, "queryfields.txt")).read()
    return sf, qf, rf


def load_template():
    src = open(os.path.join(REPO, "backend", "src", "prompt.py")).read()
    tpl = re.search(r'template="""(.*?)"""', src, re.S).group(1)
    for old, new in LEAK.items():
        assert old in tpl
        tpl = tpl.replace(old, new)
    return tpl


def build_llm(model):
    """OpenAI-compatible client on OpenRouter; provider-default temperature (not sent), as in the original runs."""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, api_key=os.environ["OPENROUTER_API_KEY"], base_url="https://openrouter.ai/api/v1",
                      timeout=300, max_retries=2)


def call_llm(llm, text):
    """One generation; returns (output_text, usage dict). Mirrors StrOutputParser(...).strip()."""
    out = llm.invoke(text)
    usage = {}
    if isinstance(out, str):
        txt = out
    else:
        txt = out.content if isinstance(out.content, str) else "".join(p.get("text", "") for p in out.content if isinstance(p, dict))
        um = getattr(out, "usage_metadata", None) or {}
        usage = {k: um.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")}
        rm = (getattr(out, "response_metadata", None) or {})
        usage["provider_model"] = rm.get("model_name") or rm.get("model")
    return txt.strip(), usage


def query_uniprot(q, limit=1):
    r = requests.get("https://rest.uniprot.org/uniprotkb/search", params={"query": q, "format": "json", "size": limit}, timeout=30)
    r.raise_for_status()
    return r.json(), int(r.headers.get("X-Total-Results", 0)), r.headers.get("X-UniProt-Release")


def with_backoff(fn, *a, tries=6):
    for k in range(tries):
        try:
            return fn(*a)
        except Exception as e:
            msg = str(e)
            if any(s in msg for s in ("429", "Rate limit", "rate limit", "RESOURCE_EXHAUSTED", "503", "overloaded")) and k < tries - 1:
                time.sleep(15 * (k + 1)); continue
            raise


def main(model, limit=None, rows_range=None, tag="", prompt_version="v2"):
    os.makedirs(OUT_DIR, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9.-]+", "_", model)
    OUT = os.path.join(OUT_DIR, slug + (f".{tag}" if tag else "") + ".jsonl")
    qs = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark_audited.csv"))
    sf, qf, rf = load_fields(); tpl = load_template()
    llm = build_llm(model)
    done = set()
    import glob as _g
    for fn in _g.glob(os.path.join(OUT_DIR, slug + "*.jsonl")):
        for line in open(fn):
            d = json.loads(line)
            if d["model"] == model and d.get("final"):
                done.add(d["row"])
    rows = qs.row.tolist()[: limit or None]
    if rows_range: rows = [r for r in rows if rows_range[0] <= r <= rows_range[1]]
    for row in rows:
        if row in done:
            continue
        question = qs.loc[qs.row == row, "revised_question"].iloc[0]
        if prompt_version == "v2":
            sys.path.insert(0, os.path.join(REPO, "backend", "src")); import prompt_v2
            prompt_text = prompt_v2.build_prompt_text(question, ASSET)
        else:
            prompt_text = tpl.format(question=question, searchfields=sf, queryfields=qf, resultfields=rf)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            rec = dict(model=model, prompt_version=prompt_version, row=int(row), question=question, attempt=attempt, ts=datetime.datetime.utcnow().isoformat() + "Z")
            t0 = time.time()
            try:
                q, usage = with_backoff(call_llm, llm, prompt_text)
                rec.update(query=q, llm_seconds=round(time.time() - t0, 2), **{f"usage_{k}": v for k, v in usage.items()})
                res, total, rel = query_uniprot(q, 1)
                rec.update(uniprot_total=total, uniprot_release=rel, has_result=bool(res.get("results")), error=None)
            except Exception as e:
                rec.update(query=rec.get("query"), has_result=False, error=f"{type(e).__name__}: {str(e)[:300]}")
            rec["final"] = rec["has_result"] or attempt == MAX_ATTEMPTS
            with open(OUT, "a") as f:
                f.write(json.dumps(rec) + "\n")
            if rec["final"]:
                break
            time.sleep(SLEEP_ATTEMPT)
        time.sleep(SLEEP_QUESTION)


if __name__ == "__main__":
    m = sys.argv[1]; lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    rr = tuple(map(int, sys.argv[sys.argv.index("--rows") + 1].split("-"))) if "--rows" in sys.argv else None
    tag = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else ""
    pv = sys.argv[sys.argv.index("--prompt") + 1] if "--prompt" in sys.argv else "v2"
    main(m, lim, rr, tag, pv)
