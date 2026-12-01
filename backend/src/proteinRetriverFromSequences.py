import pandas as pd
import sqlite3
from annoy import AnnoyIndex
from src.prott5Embedder import getEmbeddings
from src import globalRerank

def searchSpecificEmbedding(embedding, topK, annoydb="asset/protein_embeddings_2.ann", db_path="asset/protein_index2.db", embeddingDimension=1024, query_seq=None):
    """
    Return a DataFrame of the topK proteins most similar to the query.
    Embedding search (Annoy, angular distance) proposes candidates; when the query sequence is given, the
    globalRerank.N_CANDIDATES nearest candidates are re-ordered by global alignment score with the query
    (Section 3.2 of the revised manuscript). Without query_seq the embedding order is kept.
    """
    annoyIndex = AnnoyIndex(embeddingDimension, 'angular')
    annoyIndex.load(annoydb)
    n = max(topK, globalRerank.N_CANDIDATES) if query_seq else topK
    neighbor_ids, distances = annoyIndex.get_nns_by_vector(embedding, n, include_distances=True)

    columns = [
        'Protein ID', 'Short Name', 'Protein Name',
        'Organism', 'Taxon ID', 'Gene Name', 'pe', 'sv', 'Distance', 'Global score', 'Global identity'
    ]
    conn = sqlite3.connect(db_path)
    try:
        ph = ",".join("?" * len(neighbor_ids))
        idmap = dict(conn.execute(f"SELECT index_id, protein_id FROM id_map WHERE index_id IN ({ph})", neighbor_ids))
        accs = [idmap[i] for i in neighbor_ids if i in idmap]
        dist = {idmap[i]: d for i, d in zip(neighbor_ids, distances) if i in idmap}
        ph = ",".join("?" * len(accs))
        info = {r[0]: r[1:] for r in conn.execute(
            f"SELECT protein_id, protein_name, type, os, ox, gn, pe, sv FROM protein_info WHERE protein_id IN ({ph})", accs)}
    finally:
        conn.close()

    if query_seq:
        ranked = globalRerank.rerank(query_seq, accs, db_path)[:topK]
    else:
        ranked = [(a, None, None) for a in accs[:topK]]

    records = []
    for acc, score, ident in ranked:
        meta = info.get(acc)
        row = dict.fromkeys(columns, "")
        row.update({'Protein ID': acc, 'Distance': dist[acc], 'Global score': score, 'Global identity': ident})
        if meta:
            row.update(dict(zip(['Short Name', 'Protein Name', 'Organism', 'Taxon ID', 'Gene Name', 'pe', 'sv'], meta)))
        records.append(row)
    return pd.DataFrame(records, columns=columns).reset_index(drop=True)


def retrieveRelatedProteinsFromSequences(sequence, topK, db_path="asset/protein_index2.db"):
    """
    Embed a query sequence, fetch the topK most similar proteins
    via searchSpecificEmbedding, then pull their full content.-
    """
    # strip FASTA header if present
    raw = sequence.strip()
    if raw.startswith(">"):
        seq = "".join(line for line in raw.splitlines() if not line.startswith(">"))
    else:
        seq = raw.replace("\n", "").strip()

    # get the embedding
    embDict, _ = getEmbeddings(
        seq_dict={"query_protein": seq},
        visualize=True,
        per_protein=True
    )
    if "query_protein" not in embDict:
        raise ValueError(
            f"Embedding dict missing key 'query_protein'; got {list(embDict.keys())}"
        )
    query_emb = embDict["query_protein"]

    # retrieve topK similar proteins (metadata + similarity)
    sim_df = searchSpecificEmbedding(query_emb, topK=topK, query_seq=seq)

    # extract just the IDs
    proteins = sim_df["Protein ID"].tolist()
    if not proteins:
        # no hits -> empty result
        return pd.DataFrame(columns=["Protein ID", "Content"])

    # query the content table for these proteins
    # two-step lookup: accession -> file_id in the small mapping table, then content by primary key
    # (a JOIN filtered on the unindexed protein_id column scanned the whole flat_files table, ~30 s per query)
    conn = sqlite3.connect(db_path)
    ph = ",".join("?" for _ in proteins)
    # flat_files_mapping.file_id is INTEGER, flat_files.file_id is TEXT
    fmap = {pid: str(fid) for pid, fid in conn.execute(f"SELECT protein_id, file_id FROM flat_files_mapping WHERE protein_id IN ({ph})", proteins)}
    fids = list(dict.fromkeys(fmap.values()))
    ph = ",".join("?" for _ in fids)
    content = dict(conn.execute(f"SELECT file_id, content FROM flat_files WHERE file_id IN ({ph})", fids)) if fids else {}
    conn.close()
    content_df = pd.DataFrame([(pid, content[fmap[pid]]) for pid in proteins if pid in fmap and fmap[pid] in content],
                              columns=["protein_id", "content"])

    # SQL "IN" does not preserve order: keep the retrieval (re-ranked) order
    order = {p: r for r, p in enumerate(proteins)}
    content_df = content_df.assign(_rank=content_df["protein_id"].map(order)).sort_values("_rank", kind="stable")

    # carry each document's global identity to the query (from the re-ranking) into the RAG context
    ident = dict(zip(sim_df["Protein ID"], sim_df["Global identity"]))
    content_df = content_df.assign(**{"Global identity": content_df["protein_id"].map(ident)})

    return (
        content_df.drop(columns=["_rank"])
        .rename(columns={"protein_id": "Protein ID", "content": "Content"})
        .reset_index(drop=True)
    )
