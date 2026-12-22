from fastapi import FastAPI, HTTPException, Body, Request
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
import logging, io, time, sqlite3, threading
from datetime import datetime
from typing import List

import os
import pandas as pd
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

from langchain_openai import ChatOpenAI
from langchain_google_genai import GoogleGenerativeAI, ChatGoogleGenerativeAI
from langchain_anthropic import ChatAnthropic
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from langchain_mistralai.chat_models import ChatMistralAI
from langchain_groq import ChatGroq

from src.prompt import query_uniprot, generate_solr_query
from src.prompt_v2 import generate_solr_query_v2
from src.promptForRag import answerWithProteins
from src.relevantGOIdFinder import findRelatedGoIds
from src.relevantProteinFinder import searchSpecificEmbedding
from src import globalRerank
from src.prott5Embedder import load_t5, getEmbeddings
from src.proteinRetriverFromFlatFiles import load_vectorstore
from src.proteinRetriverFromBM25 import bm25_initialize

from configModels import get_provider_for_model_name
from model_errors import check_model_error, MODEL_MESSAGE

load_dotenv()

# ProteinSearch prompt version: "v2" (default; revised prompt, src/prompt_v2.py) or "v1" (original prompt,
# src/prompt.py). Set PROTEINSEARCH_PROMPT_VERSION=v1 in the environment to restore the original behaviour.
PROTEINSEARCH_PROMPT_VERSION = os.getenv("PROTEINSEARCH_PROMPT_VERSION", "v2").lower()

app = FastAPI()
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

sqliteDb = "asset/protein_index2.db"

# set up in-memory log capture
log_stream = io.StringIO()
logging.basicConfig(
    stream=log_stream,
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("backend")


PROVIDER_ENV_VARS = {
    "OpenAI": "OPENAI_API_KEY",
    "Google": "GOOGLE_API_KEY",
    "Anthropic": "ANTHROPIC_API_KEY",
    "Groq": "GROQ_API_KEY",
    "Mistral": "MISTRAL_API_KEY",
    "Nvidia": "NVIDIA_API_KEY",
    "OpenRouter": "OPENROUTER_API_KEY",
}

STORED_KEY_SENTINEL = "__SERVER_STORED_API_KEY__"

# Opt in only after granting the server key access to the chosen model.
OPENAI_EMBEDDED_MODEL = os.getenv("PROQUEST_OPENAI_MODEL")
EMBEDDED_OPENAI_LIMITS = ((60, 2), (3600, 20), (86400, 50))  # (window_seconds, max_requests)
_embedded_openai_usage: dict[str, list[float]] = {}
_embedded_openai_lock = threading.Lock()
# Set TRUSTED_PROXY=1 only when running behind a reverse proxy you control
# (nginx, cloudflare, etc.). Otherwise X-Forwarded-For can be spoofed by clients.
_trust_forwarded_for = os.getenv("TRUSTED_PROXY", "").lower() in ("1", "true", "yes")


def _client_id(request: Request) -> str:
    if _trust_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "anonymous"


def _enforce_embedded_openai_rate(client_id: str):
    now = time.time()
    max_window = max(window for window, _ in EMBEDDED_OPENAI_LIMITS)
    with _embedded_openai_lock:
        history = [t for t in _embedded_openai_usage.get(client_id, []) if now - t < max_window]
        for window, limit in EMBEDDED_OPENAI_LIMITS:
            if sum(1 for t in history if now - t < window) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail=(
                        f"Rate limit reached "
                        f"(max {limit} request(s) per {window}s). "
                        f"Please use your own API key or try again later."
                    ),
                )
        history.append(now)
        _embedded_openai_usage[client_id] = history


def build_llm(model_name: str, api_key: str | None, temperature: float | None, chat_mode: bool = False, client_id: str | None = None):
    provider = get_provider_for_model_name(model_name)
    if not provider:
        raise HTTPException(400, MODEL_MESSAGE)

    use_stored_key = api_key == STORED_KEY_SENTINEL

    if use_stored_key:
        if provider == "OpenAI":
            if not OPENAI_EMBEDDED_MODEL:
                raise HTTPException(400, "Use your own OpenAI key or choose Google.")
            if model_name != OPENAI_EMBEDDED_MODEL:
                raise ValueError(
                    f"Stored key is only available for model '{OPENAI_EMBEDDED_MODEL}'."
                )
            _enforce_embedded_openai_rate(client_id or "anonymous")
        env_var = PROVIDER_ENV_VARS.get(provider)
        if env_var:
            api_key = os.getenv(env_var)
    elif not api_key:
        raise ValueError(f"No API key provided for provider {provider}")

    if not api_key:
        raise ValueError(f"No API key available for provider {provider}")

    kwargs = {}
    if temperature is not None and provider not in ("OpenAI", "Anthropic"):
        kwargs["temperature"] = temperature

    if provider == "OpenAI":
        return ChatOpenAI(model=model_name, api_key=api_key, **kwargs)

    if provider == "Google":
        google_model = ChatGoogleGenerativeAI if chat_mode else GoogleGenerativeAI
        return google_model(model=model_name, google_api_key=api_key, transport="rest", **kwargs)

    if provider == "Anthropic":
        return ChatAnthropic(
            model=model_name,
            anthropic_api_key=api_key,
            **kwargs,
        )

    if provider == "Groq":
        return ChatGroq(
            model_name=model_name,
            groq_api_key=api_key,
            **kwargs,
        )

    if provider == "Mistral":
        return ChatMistralAI(
            model=model_name,
            api_key=api_key,
            **kwargs,
        )

    if provider == "Nvidia":
        return ChatNVIDIA(
            model=model_name,
            api_key=api_key,
            **kwargs,
        )

    if provider == "OpenRouter":
        return ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            **kwargs,
        )

    raise ValueError(f"Unsupported provider {provider}")



@app.get("/available_api_keys")
def get_available_api_keys(model: str | None = None):
    keys = {}
    for provider, env_var in PROVIDER_ENV_VARS.items():
        if not os.getenv(env_var):
            continue
        # The embedded OpenAI key is only exposed for the gated model.
        if provider == "OpenAI" and (
            not OPENAI_EMBEDDED_MODEL or model != OPENAI_EMBEDDED_MODEL
            or get_provider_for_model_name(model) != provider
        ):
            continue
        keys[provider] = STORED_KEY_SENTINEL
    if not keys:
        return JSONResponse(content={"detail": "No keys found."}, status_code=404)
    return keys


@app.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok"}


@app.on_event("startup")
def on_startup():
    # this will download/cache & move to GPU/CPU exactly once
    load_vectorstore()
    print("[FastAPI] Chromadb (chroma_uniprot_nomic) & embedder (nomic-ai/nomic-embed-text-v1) loaded on startup."
    )
    load_t5()
    print("[FastAPI] ProtT5 model loaded on startup.")
    bm25_initialize()
    print("[FastAPI] Documentes related to BM25 loaded on startup.")


class LLMRequest(BaseModel):
    model: str
    api_key: str
    verbose: bool
    limit: int
    retry_count: int
    question: str
    temperature: float | None = None 


class LLMResponse(BaseModel):
    solr_query: str
    results: dict
    logs: str | None = None


@app.post("/llm_query", response_model=LLMResponse)
def llm_query(req: LLMRequest, request: Request):
    # clear previous logs
    log_stream.truncate(0)
    log_stream.seek(0)

    # load fields from SQLite + txt
    conn = sqlite3.connect(sqliteDb)
    cur = conn.cursor()
    cur.execute("SELECT * FROM search_fields")
    searchfields = cur.fetchall()
    with open("asset/queryfields.txt") as f:
        queryfields = f.read()
    cur.execute("SELECT * FROM result_fields")
    resultfields = cur.fetchall()
    conn.close()

    try:
        m = req.model
        llm = build_llm(m, req.api_key, req.temperature, client_id=_client_id(request))

        if req.verbose:
            logger.info(f"Using model={m}, question={req.question}, limit={req.limit}, retries={req.retry_count}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

    # retry loop to generate Solr query + fetch
    solr_query = ""
    results = {"results": []}
    last_error = None
    for attempt in range(1, req.retry_count + 1):
        try:
            if req.verbose:
                logger.info(f"Attempt {attempt}: generating Solr query")
            if PROTEINSEARCH_PROMPT_VERSION == "v1":
                solr_query = generate_solr_query(
                    req.question, llm, searchfields, queryfields, resultfields
                )
            else:
                solr_query = generate_solr_query_v2(req.question, llm, asset_dir="asset")
            results = query_uniprot(solr_query, req.limit)
            last_error = None
            if results.get("results"):
                if req.verbose:
                    logger.info(f"Success on attempt {attempt}")
                break
            else:
                if req.verbose:
                    logger.warning(f"No results on attempt {attempt}")
        except Exception as e:
            check_model_error(e)
            last_error = e
            logger.error("Search attempt %s failed (%s)", attempt, type(e).__name__)
        time.sleep(3)

    if not results.get("results") and last_error is not None:
        raise HTTPException(
            status_code=502,
            detail="Search failed. Check the selected model and UniProt availability.",
        )

    return LLMResponse(
        solr_query=solr_query,
        results=results,
        logs=(log_stream.getvalue() if req.verbose else None)
    )


class VectorRequest(BaseModel):
    sequence: str
    similarity_threshold: float = 0.8


class VectorResponse(BaseModel):
    embedding_time: float
    search_time: float
    found_embeddings: list[dict]
    go_enrichment: list[dict]
    similarity_note: str | None = None


@app.post("/vector_search", response_model=VectorResponse)
def vector_search(req: VectorRequest):
    raw = req.sequence.strip()
    if raw.startswith(">"):
        seq = "".join(line for line in raw.splitlines() if not line.startswith(">"))
    else:
        seq = raw.replace("\n", "").strip()


    t0 = datetime.now()
    embDict, _ = getEmbeddings(
        seq_dict={"query_protein": seq},
        visualize=False,
        per_protein=True
    )
    embedding_time = (datetime.now() - t0).total_seconds()

    try:
        query_embedding = embDict["query_protein"]
    except KeyError:
        raise HTTPException(
            status_code=500,
            detail=f"Embedding dict missing key 'query_protein'; got {list(embDict.keys())}"
        )

    # nearest neighbour search
    t1 = datetime.now()
    df = searchSpecificEmbedding(query_embedding, threshold=req.similarity_threshold, query_seq=seq)
    search_time = (datetime.now() - t1).total_seconds()

    df_final = df[df["Similarity"] >= 0.90]
    found = df.to_dict(orient="records")

    proteins = [rec["Protein ID"].strip("<>").split(">")[-1] for rec in found]
    go_df = findRelatedGoIds(proteins, dbPath=sqliteDb)
    go_records = go_df.to_dict(orient="records")

    # flag distant-similarity-only results (closest hit below globalRerank.LOW_IDENTITY global identity)
    best = df["Global identity (%)"].max() / 100 if "Global identity (%)" in df.columns and len(df) else None
    note = globalRerank.low_similarity_note(best)

    return VectorResponse(
        embedding_time=embedding_time,
        search_time=search_time,
        found_embeddings=found,
        go_enrichment=go_records,
        similarity_note=note
    )


class RAGChatMessage(BaseModel):
    role: str
    content: str


class RAGRequest(BaseModel):
    model: str
    api_key: str
    question: str
    sequence: str
    top_k: int
    chat_history: List[RAGChatMessage] = Field(default_factory=list)
    temperature: float | None = None


class RAGResponse(BaseModel):
    answer: str
    protein_ids: List[str]
    suggested_followups: List[str]


def safe_answer_with_proteins(llm, query, sequence, top_k, chat_history=None, max_attempts=6):
    try:
        print(f"Trying top_k = {top_k}")
        answer, protein_ids, suggested_followups = answerWithProteins(llm, query, sequence, top_k, chat_history)
        return answer, protein_ids, suggested_followups
    except Exception as e:
        check_model_error(e)
        print(f"Initial top_k={top_k} failed: {e}")
        last_error = e

    # if top_k failed (e.g. context too long), halve top_k until a call succeeds and keep that answer.
    # Each successful LLM call is billed in full, so we do not search upwards again for the largest k
    # that would fit (the earlier binary search made several full-cost calls per question).
    k = top_k
    for _ in range(max_attempts):
        k = k // 2
        if k < 1:
            break
        print(f"Trying fallback top_k = {k}")
        try:
            return answerWithProteins(llm, query, sequence, k, chat_history)
        except Exception as e:
            check_model_error(e)
            print(f"Error at top_k = {k}: {e}")
            last_error = e

    raise RuntimeError(f"Token limit error even at low top_k. Last error: {last_error}")

@app.post("/rag_order", response_model=RAGResponse)
def rag_order(req: RAGRequest, request: Request):
    try:
        m = req.model
        llm = build_llm(m, req.api_key, req.temperature, chat_mode=True, client_id=_client_id(request))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Model init error: {e}")

    try:
        chat_history = [
            message.model_dump() if hasattr(message, "model_dump") else message.dict()
            for message in req.chat_history
        ]
        answer, protein_ids, suggested_followups = safe_answer_with_proteins(
            llm,
            req.question,
            req.sequence,
            req.top_k,
            chat_history,
        )
        if answer is None:
            answer = ""
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RAG generation failed: {e}")

    return RAGResponse(answer=answer, protein_ids=protein_ids, suggested_followups=suggested_followups or [])

class RAGProteinListRequest(BaseModel):
    protein_ids: List[str]

class RAGProteinInfoResponse(BaseModel):
    found_info: list[dict]

@app.post("/rag_order/protein_info", response_model=RAGProteinInfoResponse)
def rag_order_with_protein_info(req: RAGProteinListRequest):
    protein_ids = req.protein_ids
    columns = ['Protein ID', 'Short Name', 'Protein Name', 'Organism', 'Taxon ID', 'Gene Name', 'pe', 'sv']
    results = pd.DataFrame(columns=columns)

    conn = sqlite3.connect(sqliteDb)

    for pid in protein_ids:
        infoDf = pd.read_sql_query(
            "SELECT protein_name, type, os, ox, gn, pe, sv FROM protein_info WHERE protein_id = ?", conn, params=(pid,)
        )

        if not infoDf.empty:
            row = {
                'Protein ID': pid,
                'Short Name': infoDf.iloc[0]['protein_name'],
                'Protein Name': infoDf.iloc[0]['type'],
                'Organism': infoDf.iloc[0]['os'],
                'Taxon ID': infoDf.iloc[0]['ox'],
                'Gene Name': infoDf.iloc[0]['gn'],
                'pe': infoDf.iloc[0]['pe'],
                'sv': infoDf.iloc[0]['sv']
            }
        else:
            row = dict.fromkeys(columns, "")
            row['Protein ID'] = pid
        results.loc[len(results)] = row

    conn.close()

    return RAGProteinInfoResponse(found_info=results.to_dict(orient="records"))
