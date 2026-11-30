import sqlite3
import pandas as pd
from langchain_community.vectorstores import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

QUERY_PREFIX = "search_query: "
CHUNK_OVERFETCH = 4

# module‐level cache
_embedder: HuggingFaceEmbeddings | None = None
_vectordb: Chroma | None = None

def load_vectorstore(chroma_dir = "asset/chroma_uniprot_nomic") -> Chroma:
    """
    Instantiate (or reuse) a HuggingFaceEmbeddings + Chroma vectorstore
    """
    global _embedder, _vectordb
    if _embedder is None or _vectordb is None:
        # initialize once
        _embedder = HuggingFaceEmbeddings(
            model_name="nomic-ai/nomic-embed-text-v1",
            model_kwargs={"trust_remote_code": True},
            encode_kwargs={"normalize_embeddings": True},
        )
        _vectordb = Chroma(
            persist_directory=chroma_dir,
            embedding_function=_embedder
        )
    return _vectordb

def retrieveRelatedProteins(query, top_k, db_path = "asset/protein_index2.db"):
    # get or create the shared vectorstore
    global _vectordb
    
    if (_vectordb == None):
        print("WARNING : vectordb is none")
        _vectordb = load_vectorstore()

    # nomic-embed-text-v1 expects task prefixes: "search_query: " for queries
    # (documents are indexed with "search_document: ", see config/buildDenseIndex.py).
    # Several chunks may come from one entry, so over-fetch chunks and keep the
    # first top_k distinct entries in similarity order.
    qvec = _embedder.embed_query(QUERY_PREFIX + query)
    docs = _vectordb.similarity_search_by_vector(qvec, k=CHUNK_OVERFETCH * top_k)
    file_ids = []
    for doc in docs:
        fid = doc.metadata["protein_id"]
        if fid not in file_ids:
            file_ids.append(fid)
        if len(file_ids) == top_k:
            break

    if not file_ids:
        return pd.DataFrame(columns=["Protein ID", "Content"])

    placeholders = ",".join("?" for _ in file_ids)
    sql = f"""
      SELECT ff.file_id, ffm.protein_id, content 
      FROM flat_files ff 
      JOIN flat_files_mapping ffm 
      ON ffm.file_id = ff.file_id
      WHERE ff.file_id IN ({placeholders});
    """
    conn = sqlite3.connect(db_path)
    df   = pd.read_sql_query(sql, conn, params=file_ids)
    conn.close()

    # SQL "IN" does not preserve order: restore the similarity order before fusion
    order = {str(f): r for r, f in enumerate(file_ids)}
    df = (df.assign(_rank=df["file_id"].astype(str).map(order))
            .sort_values("_rank", kind="stable").drop(columns=["file_id", "_rank"]))

    return (
        df.rename(columns={"protein_id": "Protein ID", "content": "Content"})
          .reset_index(drop=True)
    )