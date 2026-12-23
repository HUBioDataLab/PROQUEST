import json

import pandas as pd
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from src.proteinRetriverFromBM25 import retrieveRelatedProteinsFromBM25
from src.proteinRetriverFromFTS import primary_accessions, retrieveRelatedProteinsFTS
from src.proteinRetriverFromFlatFiles import retrieveRelatedProteins
from src.proteinRetriverFromSequences import retrieveRelatedProteinsFromSequences
from src import globalRerank


FOLLOW_UPS_MARKER = "SUGGESTED_FOLLOWUPS_JSON:"
MAX_CONTEXT_TURNS = 3


def format_documents(df):
    """Protein ID + content; for sequence questions also the global sequence identity of each document to the query."""
    has_id = "Global identity" in df.columns

    def one(row):
        ident = row["Global identity"] if has_id else None
        line = f"\nGlobal sequence identity to the query: {100 * ident:.1f}%" if ident is not None and ident == ident else ""
        return f"Protein ID: {row['Protein ID']}{line}\nContent: {row['Content']}"

    return "\n\n".join(one(row) for _, row in df.iterrows())


def build_history_messages(chat_history):
    if MAX_CONTEXT_TURNS <= 0:
        return []

    history = []
    user_turns = 0

    for message in reversed(chat_history or []):
        if not isinstance(message, dict):
            continue

        role = str(message.get("role") or "").strip().lower()
        content = str(message.get("content") or "").strip()
        if role not in {"user", "assistant"} or not content:
            continue

        history.append(
            HumanMessage(content=content)
            if role == "user"
            else AIMessage(content=content)
        )

        if role == "user":
            user_turns += 1
            if user_turns >= MAX_CONTEXT_TURNS:
                break

    return list(reversed(history))


def hybridRetrieveRelatedProteins(query, top_k):
    exact = primary_accessions(query, top_k)
    if len(exact) == top_k:
        return pd.DataFrame(exact.items(), columns=["Protein ID", "Content"])
    vectordbDocs = retrieveRelatedProteins(query, top_k)
    bm25Docs = retrieveRelatedProteinsFromBM25(query, top_k)
    ftsDocs = retrieveRelatedProteinsFTS(query, top_k)

    weights = {
        "vector": 0.5,
        "bm25": 0.3,
        "fts": 0.2
    }

    def score_df(df, method_name):
        scoreMap = {}
        for rank, row in df.iterrows():
            pid = row["Protein ID"]
            score = 1.0 - (rank / top_k)  # higher rank -> higher score
            scoreMap[pid] = {
                "content": row["Content"],
                method_name: score
            }
        return scoreMap

    vectorScores = score_df(vectordbDocs, "vector")
    bm25Scores = score_df(bm25Docs, "bm25")
    ftsScores = score_df(ftsDocs, "fts")

    allPids = set(vectorScores) | set(bm25Scores) | set(ftsScores)
    combinedResults = {}

    for pid in allPids:
        scoreParts = {
            "vector": vectorScores.get(pid, {}).get("vector", 0),
            "bm25": bm25Scores.get(pid, {}).get("bm25", 0),
            "fts": ftsScores.get(pid, {}).get("fts", 0)
        }
        baseScore = (
            weights["vector"] * scoreParts["vector"] +
            weights["bm25"] * scoreParts["bm25"] +
            weights["fts"] * scoreParts["fts"]
        )
        overlapCount = sum(1 for value in scoreParts.values() if value > 0)
        overlapBoost = 1 + 0.15 * (overlapCount - 1)  # 0.15 boost per extra source
        boostedScore = baseScore * overlapBoost

        content = (vectorScores.get(pid, {}).get("content") or
                   bm25Scores.get(pid, {}).get("content") or
                   ftsScores.get(pid, {}).get("content"))

        combinedResults[pid] = {
            "Protein ID": pid,
            "Content": content,
            "Score": boostedScore
        }

    # Keep the original fusion scores for all remaining candidates.
    ranked = sorted(combinedResults.values(), key=lambda r: (-r["Score"], r["Protein ID"]))
    for row in ranked:
        exact.setdefault(row["Protein ID"], row["Content"])
    return pd.DataFrame(list(exact.items())[:top_k], columns=["Protein ID", "Content"])


def extract_answer_and_followups(raw_output):
    text = (raw_output or "").strip()
    marker_index = text.rfind(FOLLOW_UPS_MARKER)

    if marker_index == -1:
        return text, []

    answer = text[:marker_index].rstrip()
    followups_raw = text[marker_index + len(FOLLOW_UPS_MARKER):].strip()

    try:
        parsed = json.loads(followups_raw)
    except json.JSONDecodeError:
        return text, []

    if not isinstance(parsed, list):
        return text, []

    suggestions = []
    for item in parsed:
        candidate = str(item).strip()
        if candidate and candidate not in suggestions:
            suggestions.append(candidate)

    return answer, suggestions[:4]


def answerWithProteins(llm, query, sequence, top_k, chat_history=None):
    cleaned_query = (query or "").strip()
    history_messages = build_history_messages(chat_history)

    if sequence == '':
        documents_df = hybridRetrieveRelatedProteins(cleaned_query, top_k)
        formatted_documents = format_documents(documents_df)
        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", """
You are a domain-aware assistant with access to a collection of protein-related documents. Each document includes a **Protein ID** and associated **Content**.

Your task is to:
0. First decide whether the user's question is unrelated to proteins, genes, sequences, UniProt entries, annotations, pathways, domains, motifs, organisms, or molecular biology / biochemistry concepts relevant to proteins.
   If it is unrelated, return exactly this sentence and nothing else:
   "This assistant only answers protein-, sequence-, and UniProt-related questions."
1. Carefully read the user's **Question**.
2. Formulate a clear and concise answer **using only the content from the provided documents**.
3. When referencing specific information, include a citation in the format: **[Protein ID]**.
4. If the documents do not contain sufficient information to answer the question, respond using your internal knowledge and add a warning:
   **"I don't have enough information to answer this question based on the flat files. But here is an answer using my internal knowledge:"**

Style:
- **Start your answer directly with the key information.**
  Do NOT use meta-introductions such as "To address your question...",
  "Based on the provided documents...", or similar phrases.
- Use clear, concise scientific language.
- If you need to show your reasoning, weave it briefly into the answer itself, without long preambles.
- Treat earlier chat turns as supporting context only.
- Always prioritize the latest user message and the retrieved protein documents over earlier turns.
- After your answer, add one final line exactly in this format:
  SUGGESTED_FOLLOWUPS_JSON: ["follow-up question 1", "follow-up question 2", "follow-up question 3"]
- Make the follow-up questions specific and relevant to the current answer, using only the retrieved protein documents shown above.
- Do not suggest any follow-up that requires external facts or internal knowledge beyond those documents.
- Do not use code fences.
""".strip()),
                MessagesPlaceholder("chat_history"),
                ("human", """
**Question:**
{query}

**Protein Documents:**
{documents}

---
**Your Answer:**
""".strip()),
            ]
        )
    else:
        documents_df = retrieveRelatedProteinsFromSequences(sequence, top_k)
        formatted_documents = format_documents(documents_df)
        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", """
You are a domain-aware assistant with access to a collection of protein-related documents. Each document contains a **Protein ID** and its associated **Content**.

The user has provided a **specific protein sequence**, and the following documents were retrieved based on their similarity to that sequence.

IMPORTANT: The user's protein sequence has already been used to retrieve these documents via sequence-similarity search. You do not need to re-process the sequence. Each document also states its global sequence identity to the user's sequence: the higher the identity, the stronger the evidence that the document describes a protein like the user's. If the question mentions phrases like "given sequence," "below sequence," or "given protein," treat them as references to this pre-processed input and rely solely on the provided documents for your answer.

Your task is to:
0. First decide whether the user's question is unrelated to proteins, genes, sequences, UniProt entries, annotations, pathways, domains, motifs, organisms, or molecular biology / biochemistry concepts relevant to proteins.
   If it is unrelated, return exactly this sentence and nothing else:
   "This assistant only answers protein-, sequence-, and UniProt-related questions."
1. Read the user's **Question** carefully.
2. Generate a clear, concise, and accurate answer **using only the content from the provided documents**.
3. When referencing information from the documents, cite the relevant **Protein ID** in this format: **[Protein ID]**.
4. If the documents do not contain sufficient information to answer the question, respond using your internal knowledge and add a warning:
   **"I don't have enough information to answer this question based on the flat files. But here is an answer using my internal knowledge:"**

Style:
- **Start your answer directly with the key information.**
  Do NOT use meta-introductions such as "To address your question...",
  "Based on the following sequence...", or similar phrases.
- Use clear, concise scientific language.
- If you need to show your reasoning, weave it briefly into the answer itself, without long preambles.
- Treat earlier chat turns as supporting context only.
- Always prioritize the latest user message and the retrieved protein documents over earlier turns.
- After your answer, add one final line exactly in this format:
  SUGGESTED_FOLLOWUPS_JSON: ["follow-up question 1", "follow-up question 2", "follow-up question 3"]
- Make the follow-up questions specific and relevant to the current answer, using only the retrieved protein documents shown above.
- Do not suggest any follow-up that requires external facts or internal knowledge beyond those documents.
- Do not use code fences.
""".strip()),
                MessagesPlaceholder("chat_history"),
                ("human", """
**Question:**
{query}

**Protein Documents (retrieved based on similarity to the input protein sequence):**
{documents}

---
**Your Answer:**
""".strip()),
            ]
        )

    chain = prompt | llm | StrOutputParser()
    raw_output = chain.invoke(
        {
            "query": cleaned_query,
            "documents": formatted_documents,
            "chat_history": history_messages,
        }
    )
    answer, suggested_followups = extract_answer_and_followups(raw_output)

    # sequence questions: fixed note when the closest retrieved protein is below the global-identity threshold
    if sequence != '' and "Global identity" in documents_df.columns and len(documents_df):
        note = globalRerank.low_similarity_note(documents_df["Global identity"].max())
        if note:
            answer = f"**Note:** {note}\n\n{answer}"

    protein_ids = documents_df["Protein ID"].tolist()
    return answer, protein_ids, suggested_followups
