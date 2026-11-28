"""Base-LLM baseline for ProteinSearch: same model, no ProteinSearch schema prompt.
Prompt: a plain instruction only (no field list, rules or examples). Output is used as returned (stripped),
exactly as in ProteinSearch (StrOutputParser().strip()); no extra cleaning."""
import json, os, sys, time
import requests, pandas as pd
from langchain_openai import ChatOpenAI

BASE_PROMPT = ("Write a UniProtKB search query, in the query syntax of the UniProt website and REST API, "
               "that retrieves the UniProtKB entries answering the following question. "
               "Return only the query, with no explanation.\n\nQuestion: {question}")

def run(model, rows, out, max_attempts=1):
    llm = ChatOpenAI(model=model, api_key=os.environ["OPENROUTER_API_KEY"], base_url="https://openrouter.ai/api/v1", timeout=300)
    qs = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark_audited.csv")).set_index("row")
    with open(out, "a") as f:
        for row in rows:
            q = qs.loc[row, "revised_question"]
            for attempt in range(1, max_attempts + 1):
                t0 = time.time(); rec = dict(model=model, condition="base LLM", row=row, question=q, attempt=attempt)
                try:
                    m = llm.invoke(BASE_PROMPT.format(question=q))
                    txt = m.content.strip(); um = m.usage_metadata or {}
                    rec.update(query=txt, llm_seconds=round(time.time() - t0, 2), usage_input_tokens=um.get("input_tokens"), usage_output_tokens=um.get("output_tokens"))
                    r = requests.get("https://rest.uniprot.org/uniprotkb/search", params={"query": txt, "format": "json", "size": 1}, timeout=30)
                    r.raise_for_status(); rec.update(uniprot_total=int(r.headers.get("X-Total-Results", 0)), has_result=bool(r.json().get("results")), error=None)
                except Exception as e:
                    rec.update(has_result=False, error=f"{type(e).__name__}: {str(e)[:200]}")
                rec["final"] = rec["has_result"] or attempt == max_attempts
                f.write(json.dumps(rec) + "\n"); f.flush()
                if rec["final"]:
                    break
                time.sleep(3)
            time.sleep(5)

if __name__ == "__main__":
    run(sys.argv[1], [int(x) for x in sys.argv[2].split(",")], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 1)
