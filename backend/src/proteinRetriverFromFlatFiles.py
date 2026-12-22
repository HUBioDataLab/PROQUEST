import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
from langchain_community.vectorstores import Chroma
from langchain_huggingface import HuggingFaceEmbeddings


QUERY_PREFIX = "search_query: "
CHUNK_OVERFETCH = 4

_vectordb: Chroma | None = None


def load_vectorstore(chroma_dir="asset/chroma_uniprot_nomic") -> Chroma:
    global _vectordb
    if _vectordb is None:
        if not (Path(chroma_dir) / "chroma.sqlite3").is_file():
            raise RuntimeError(f"ProteinChat dense index is missing: {chroma_dir}")
        embedder = HuggingFaceEmbeddings(
            model_name="nomic-ai/nomic-embed-text-v1",
            model_kwargs={"trust_remote_code": True},
            encode_kwargs={"normalize_embeddings": True},
        )
        vectorstore = Chroma(
            persist_directory=chroma_dir,
            embedding_function=embedder,
        )
        if vectorstore._collection.count() == 0:
            raise RuntimeError(f"ProteinChat dense index is empty: {chroma_dir}")
        _vectordb = vectorstore
    return _vectordb


def retrieveRelatedProteins(query, top_k, db_path="asset/protein_index2.db"):
    if top_k <= 0:
        return pd.DataFrame(columns=["Protein ID", "Content"])

    docs = load_vectorstore().similarity_search(
        QUERY_PREFIX + query, k=CHUNK_OVERFETCH * top_k
    )
    file_ids = list(dict.fromkeys(doc.metadata["protein_id"] for doc in docs))[:top_k]
    if not file_ids:
        return pd.DataFrame(columns=["Protein ID", "Content"])

    placeholders = ",".join("?" for _ in file_ids)
    sql = f"""
      SELECT ff.file_id, ffm.protein_id AS "Protein ID", ff.content AS "Content"
      FROM flat_files ff
      JOIN flat_files_mapping ffm ON ffm.file_id = ff.file_id
      WHERE ff.file_id IN ({placeholders})
      ORDER BY ffm.protein_id
    """
    with closing(sqlite3.connect(db_path)) as conn:
        rows = pd.read_sql_query(sql, conn, params=file_ids)

    ranks = {str(file_id): rank for rank, file_id in enumerate(file_ids)}
    return (
        rows.sort_values("file_id", key=lambda ids: ids.astype(str).map(ranks), kind="stable")
        .drop(columns="file_id")
        .reset_index(drop=True)
    )
