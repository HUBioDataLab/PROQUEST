import sqlite3
import re
import pandas as pd

# Full-text retrieval over the SQLite FTS5 index (flat_files_fts).
# Revision (2026): (1) identifiers in the question (UniProt accessions, EC numbers,
# gene symbols) are looked up as exact phrases first; (2) the remaining keywords are
# combined in ONE OR query ranked by FTS5 bm25 relevance (ORDER BY rank). The earlier
# version required all words of each sub-query to match and took the first LIMIT
# matches without relevance ordering, so many questions returned no entries.

STOP = {'what','which','who','whom','whose','are','is','the','of','in','on','to','there','those','this','these','and','information','a','an',
 'do','does','did','can','could','should','would','please','just','only','also','even','still','yet','already','however','how','when','where',
 'why','at','by','for','from','with','about','as','into','like','through','over','before','after','above','below','between','but','or','nor',
 'so','if','than','because','he','she','it','its','they','we','you','him','her','them','us','your','my','our','was','were','be','been','being',
 'has','have','had','will','shall','may','might','must','let','not','no','any','all','each','other','such','their','that','its','one','two',
 'protein','proteins','role','roles','function','functions','functional','describe','described','annotated','annotation','annotations','type',
 'types','based','specific','known','associated','involved','play','plays','played','result','results','resulting','its','entry','uniprot',
 'kind','form','forms','particular','given','according','listed','list','identify','identified','name','named','called','mean','means',
 'significance','important','key','main','primary','major','affect','affects','effect','effects','change','changes','what'}
ACC = re.compile(r'\b([OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})\b')
EC = re.compile(r'\bEC\s?(\d+\.\d+\.\d+\.[\d-]+)')
GENE = re.compile(r'\b([A-Z][A-Za-z0-9\-]{1,11})\b')
COMMON = {'DNA','RNA','ATP','GTP','ADP','NADH','NADPH','NAD','FAD','EGF','RNAP','II','III','IV','CoA','UniProt','GO','EC','PTM','I','A'}

def identifiers(q):
    ids = set(ACC.findall(q)) | {"EC " + e for e in EC.findall(q)}
    for m in re.findall(r'\(([A-Za-z][A-Za-z0-9\-]{1,11})\)', q):
        if m not in COMMON and (re.search(r'\d', m) or m.isupper()): ids.add(m)
    for t in GENE.findall(q):
        if t not in COMMON and re.search(r'\d', t) and re.search(r'[A-Z]', t) and not re.fullmatch(r'[A-Z]?\d+', t): ids.add(t)
    return sorted(ids)

def _fts(cursor, match, k):
    try:
        return [r[0] for r in cursor.execute(
            "SELECT content FROM flat_files_fts WHERE flat_files_fts MATCH ? ORDER BY rank LIMIT ?;",
            (match, k)).fetchall()]
    except sqlite3.Error as e:
        print(f"SQLite ERROR: {e}")
        return []

def _accession(content):
    m = re.search(r'^AC\s+(\w+);', content, re.MULTILINE)
    return m.group(1) if m else None

def primary_accessions(query, top_k, db_path="asset/protein_index2.db"):
    """Resolve primary accessions in mention order, independent of FTS cross-references."""
    ids = list(dict.fromkeys(ACC.findall(query.upper())))[:top_k]
    if not ids:
        return {}
    conn = sqlite3.connect(db_path)
    try:
        hits = {}
        for pid in ids:
            row = conn.execute(
                "SELECT f.content FROM flat_files_mapping m JOIN flat_files f "
                "ON f.file_id = CAST(m.file_id AS TEXT) WHERE m.protein_id = ?", (pid,)
            ).fetchone()
            if row and _accession(row[0]) == pid:
                hits[pid] = row[0]
        return hits
    finally:
        conn.close()


def retrieveRelatedProteinsFTS(query, top_k=10, db_path="asset/protein_index2.db"):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    hits = {}
    try:
        for ident in identifiers(query):                       # exact identifier phrases first
            for c in _fts(cursor, '"' + ident.replace('"', '') + '"', top_k):
                a = _accession(c)
                if a and a not in hits:
                    hits[a] = c
        words = [w for w in re.findall(r'[a-z0-9]+', query.lower()) if w not in STOP and len(w) > 1]
        words = list(dict.fromkeys(words))
        if words:
            for c in _fts(cursor, " OR ".join(words), top_k):  # relevance-ranked keyword query
                a = _accession(c)
                if a and a not in hits:
                    hits[a] = c
    finally:
        conn.close()
    results = list(hits.items())[:top_k]
    return pd.DataFrame(results, columns=["Protein ID", "Content"]).reset_index(drop=True)
