"""Global-alignment re-ranking of embedding-search candidates (SeqSim).

ProtT5 embedding search proposes candidates quickly; the candidates are then re-ordered by the score of a global
(Needleman-Wunsch) alignment with the query, BLOSUM62, gap opening 11 and extension 1. The revision evaluation
(Section 3.2) used 200 candidates. Sequences are read from asset/uniprot_sprot.fasta (same release as the index), loaded once.
Requires the parasail-python package.
"""
import parasail

N_CANDIDATES = 200
GAP_OPEN, GAP_EXTEND = 11, 1
SEQ_FASTA = "asset/uniprot_sprot.fasta"
_MATRIX = parasail.blosum62


_SEQS = None


def _load_sequences(fasta_path):
    """Load the Swiss-Prot sequences (same release as the index) once into memory: {accession: sequence}."""
    global _SEQS
    if _SEQS is None:
        seqs, acc, buf = {}, None, []
        with open(fasta_path) as fh:
            for line in fh:
                if line.startswith(">"):
                    if acc:
                        seqs[acc] = "".join(buf)
                    parts = line[1:].split("|")
                    acc, buf = (parts[1] if len(parts) > 2 else parts[0].split()[0]), []
                else:
                    buf.append(line.strip())
        if acc:
            seqs[acc] = "".join(buf)
        _SEQS = seqs
    return _SEQS


def fetch_sequences(accessions, fasta_path=SEQ_FASTA):
    """Return {accession: sequence} for the given accessions (the stored flat files carry no sequence block)."""
    seqs = _load_sequences(fasta_path)
    return {a: seqs[a] for a in dict.fromkeys(accessions) if a in seqs}


def global_alignment(query_seq, target_seq):
    """Return (score, identity) of the global alignment; identity = identical positions / alignment length."""
    r = parasail.nw_stats_striped_16(query_seq, target_seq, GAP_OPEN, GAP_EXTEND, _MATRIX)
    return r.score, (r.matches / r.length if r.length else 0.0)


def rerank(query_seq, accessions, db_path=None, fasta_path=SEQ_FASTA):
    """Re-order candidate accessions by global alignment score with the query (descending).
    Returns a list of (accession, score, identity); candidates without a stored sequence are dropped."""
    seqs = fetch_sequences(accessions, fasta_path)
    scored = [(a, *global_alignment(query_seq, seqs[a])) for a in dict.fromkeys(accessions) if a in seqs]
    return sorted(scored, key=lambda x: -x[1])
