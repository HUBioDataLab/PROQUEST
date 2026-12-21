"""Build the ProteinChat dense (semantic) index from the UniProtKB/Swiss-Prot flat-file entries.

Revision (2026) settings, used for the evaluation reported in the manuscript:
  * model nomic-ai/nomic-embed-text-v1, normalised embeddings, task prefix "search_document: "
    (queries use "search_query: ", see backend/src/proteinRetriverFromFlatFiles.py);
  * 1,024-token chunks with 128-token overlap; every chunk after the first starts with the
    entry header (ID, AC, DE, GN, OS, OX lines; <= 200 tokens) so that each chunk names its protein;
  * chunk metadata key "protein_id" holds the flat_files.file_id read by the retriever;
  * reads protein_index2.db read-only (no rows are re-inserted).

Usage: python config/buildDenseIndex.py [--db backend/asset/protein_index2.db] [--out backend/asset/chroma_uniprot_nomic]
Embedding 572,970 entries (2,175,283 chunks) took about 4.7 h on four GPUs (sharded runs).
"""
import argparse, re, sqlite3
import chromadb
from transformers import AutoTokenizer
from sentence_transformers import SentenceTransformer

CHUNK, OVER, HMAX = 1024, 128, 200
PFX = "search_document: "
ap = argparse.ArgumentParser()
ap.add_argument("--db", default="backend/asset/protein_index2.db")
ap.add_argument("--out", default="backend/asset/chroma_uniprot_nomic")
ap.add_argument("--batch", type=int, default=64)
args = ap.parse_args()

tok = AutoTokenizer.from_pretrained("nomic-ai/nomic-embed-text-v1", trust_remote_code=True, use_fast=True)
model = SentenceTransformer("nomic-ai/nomic-embed-text-v1", trust_remote_code=True)
model.max_seq_length = 2048
HEAD = re.compile(r"^(ID|AC|DE|GN|OS|OX)   ")

def chunks(fid, content):
    t = tok.encode(content, add_special_tokens=False)
    head = "\n".join(l for l in content.splitlines() if HEAD.match(l))
    ht = tok.encode(head, add_special_tokens=False)[:HMAX]; htxt = tok.decode(ht, skip_special_tokens=True)
    out = [(f"{fid}_0", PFX + tok.decode(t[:CHUNK], skip_special_tokens=True, clean_up_tokenization_spaces=True))]
    body = CHUNK - len(ht); start = CHUNK - OVER; cid = 1
    while start < len(t):
        seg = tok.decode(t[start:start + body], skip_special_tokens=True, clean_up_tokenization_spaces=True)
        out.append((f"{fid}_{cid}", PFX + htxt + "\n" + seg)); start += body - OVER; cid += 1
    return out

def flush(col, buf):
    emb = model.encode([b[1] for b in buf], batch_size=args.batch, normalize_embeddings=True, convert_to_numpy=True)
    col.upsert(ids=[b[0] for b in buf], embeddings=emb.tolist(), documents=[""] * len(buf), metadatas=[b[2] for b in buf])

def main():
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    col = chromadb.PersistentClient(path=args.out).get_or_create_collection("langchain")  # LangChain default name
    buf = []
    for n, (fid, content) in enumerate(conn.execute("SELECT file_id, content FROM flat_files ORDER BY rowid"), 1):
        meta = {"protein_id": int(fid) if str(fid).isdigit() else fid, "file_id": str(fid)}
        for cid, txt in chunks(fid, content):
            buf.append((cid, txt, {**meta, "chunk_id": int(cid.split("_")[-1])}))
        if len(buf) >= 4096:
            flush(col, buf); buf = []
        if n % 10000 == 0:
            print(n, "entries", col.count(), "chunks", flush=True)
    if buf:
        flush(col, buf)
    print("done", col.count(), "chunks")

if __name__ == "__main__":
    main()
