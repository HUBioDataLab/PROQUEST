# ProQuest: LLM-powered semantic exploration of the Universal Protein Resource

<img width="1511" height="801" alt="ProQuest_Figure1A" src="https://github.com/user-attachments/assets/3a92f369-12b2-40a4-bcf2-a01f05091f29" />

## Abstract

**Motivation:** Biological databases offer structured, curated knowledge extracted from the scientific literature, yet extracting meaningful insights from them becomes increasingly challenging as queries grow in complexity, particularly when the subject of inquiry spans entire sets of biological entities rather than a single gene or protein, requiring both domain expertise and familiarity with database-specific querying conventions. Large language models (LLMs) and retrieval-augmented generation (RAG) offer significant potential to address these challenges by enabling natural language-driven interaction with biological databases.

**Results:** We present ProQuest, a modular natural language interface to the UniProt Knowledgebase, the most comprehensive protein sequence and annotation database. ProQuest integrates three components: ProteinSearch, an LLM-based module that translates natural language queries into executable database queries; SeqSim, a protein sequence similarity search module leveraging language model embeddings for rapid, biologically meaningful retrieval; and ProteinChat, a hybrid RAG pipeline that aggregates evidence from multiple complementary retrieval strategies to generate accurate, grounded natural language responses. Systematic evaluation demonstrated that hybrid retrieval substantially improved biological correctness, semantic alignment, and completeness over direct LLM generation, confirming the value of grounding model outputs in curated biological evidence.

**Availability:** The ProQuest demo is publicly accessible at https://proquest.ngrok.app, and the complete source code and data are available at https://github.com/HUBioDataLab/ProQuest.


## Application Setup and Run Instructions

# PROQUEST: Protein Querying Using Semantic Technology

Comprehensive platform for protein search, retrieval, and analysis using semantic, vector, and sequence-based technologies. Includes a FastAPI backend, React/Streamlit frontend, and extensive monitoring and analysis tools.

---

## Table of Contents

1. [Project Structure](#project-structure)
2. [Prerequisites](#prerequisites)
3. [Installation & Setup](#installation--setup)
4. [Running the Application](#running-the-application)
5. [API Keys](#api-keys)
6. [Monitoring & Analysis Tools](#monitoring--analysis-tools)
7. [Testing](#testing)
8. [Assets & Data](#assets--data)
9. [Directory Reference](#directory-reference)
10. [License](#license)

---


## Project Structure

- **backend/**: FastAPI server, core logic, models, and data processing scripts
- **frontend/**: React app (with Streamlit integration) for user interface
- **config/**: Setup, database, and environment scripts
- **test/**: Test scripts, evaluation, and analysis notebooks
- **memory_monitoring/**: Resource and performance monitoring
- **backend/asset/**: All major data files, embeddings, vector DBs, and reference files

## Prerequisites

- Python 3.10+
- Node.js (for frontend)
- pip (Python package manager)
- (Recommended) Virtual environment (venv, conda, etc.)
- Permissions to install packages and run scripts

---


## Installation & Setup

### 1. Backend Setup

```bash
cd backend
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r ../config/requirements.txt  # Or install manually as needed
```

#### Create/Update Asset Database
```bash
python ../config/setUpDatabase.py
python ../config/implementVectorDatabase.py
# (Optional) python ../config/implementVectorDatabaseFromFlatFiles.py
```

#### API keys
Copy `config/env.example` to `backend/.env` and enter the keys of the LLM providers you want to use. Keys are
optional per provider. Never commit `backend/.env`. To offer a stored OpenAI key, also set
`PROQUEST_OPENAI_MODEL` to one model that your project can access. Otherwise users supply their own OpenAI key.

Both services read [the model catalog](frontend/src/modelCatalog.json). Keep this file in backend deployments.
The first active provider and its first active model are the defaults for new sessions. When a provider announces
a shutdown, add the model ID and the first unavailable UTC date (YYYY-MM-DD) to `retireOn`. Check availability
with the deployment key before promoting a replacement. Restart the backend and rebuild or reload the frontend
after catalog edits. The application never retries a failed request with another provider.

#### Prebuilt assets
Building the databases and indices takes several hours on a GPU. The prebuilt assets of the UniProtKB/Swiss-Prot
release used in the publication (SQLite database, Annoy index of ProtT5 embeddings, dense index, BM25 model and
sequences) can instead be downloaded from Zenodo (see [Assets & Data](#assets--data)) and unpacked into `backend/asset/`.
Additional Python dependency of the revised SeqSim: `pip install parasail`.

### 2. Frontend Setup

```bash
cd ../frontend
npm install
```

---

---


## Running the Application

### 1. Start Backend (FastAPI)

```bash
cd backend
uvicorn main:app --port 8000   # add --reload only for development
```
Endpoints:
- POST /llm_query
- POST /vector_search
- POST /rag_order
- GET /health

For running the public demo with automatic restart, see `deploy/DEPLOYMENT.md`.

### 2. Start Frontend (React)

```bash
cd ../frontend
npm start
```

### 3. (Optional) Start Streamlit App

```bash
python -m streamlit run main.py  # (if using Streamlit UI)
```

---



## API Keys

To use all LLM features, obtain free API keys from:

- **Google Generative AI**: [Get API key](https://aistudio.google.com/prompts/new_chat)
- **NVIDIA Models**: [Get API key](https://build.nvidia.com/ibm/granite-3_0-8b-instruct?snippet_tab=LangChain)
- **Mistral AI**: [Get API key](https://console.mistral.ai/api-keys/)

---

## Monitoring & Analysis Tools

- **memory_monitoring/**: Scripts and Excel files for memory usage
- **test/**: Extensive test and analysis scripts (e.g., `testRAG.py`, `evaluateRAGResult.py`, `visualizePerformanceBarChart.py`)

---

## Testing

Test scripts are in the `test/` directory. Example:

```bash
cd test
python testRAG.py
```

---

### ProteinSearch evaluation

The strict ProteinSearch evaluation of the revised manuscript (audited 120-question benchmark, six LLMs, revised
prompt, comparison with base LLMs) is in `test/proteinsearch_evaluation/`; see the README there.

## Assets & Data

- **Benchmark data, model outputs, judge scores, retrieval and SeqSim evaluation data and analysis scripts** of the revised manuscript: Zenodo, https://doi.org/10.5281/zenodo.25497596
- **Prebuilt search indices and reference data**: [Zenodo, 10.5281/zenodo.25532746](https://doi.org/10.5281/zenodo.25532746). The Swiss-Prot 2025_02 FASTA contains 572,970 entries. The Annoy index contains 572,607 vectors with a partially different set of accessions.
- Data of the original submission: Figshare, https://doi.org/10.6084/m9.figshare.32885441

Instructions for running the application using the provided data files or rebuilding the required assets from scratch are available in [`DATA_AND_REPRODUCIBILITY_MANIFEST.md`](./DATA_AND_REPRODUCIBILITY_MANIFEST.md).

All major data files are in `backend/asset/`:

- **protein_index2.db**: Main SQLite database
- **protein_embeddings_2.ann**: Annoy index for vector search
- **chroma_uniprot_nomic/**: Chroma vector DB
- **docs_sp.joblib**: Preprocessed docs for BM25
- **uniprot_sprot.fasta** and related files: Sequence data
- **queryfields.txt**, **result-fields.json**, **search-fields.json**: Field definitions

---

## Directory Reference

- **backend/**
   - `main.py`: FastAPI server
   - `src/`: Core logic (prompting, retrieval, embedding, etc.)
   - `asset/`: All data files, embeddings, and vector DBs
   - `modeldir/`: HuggingFace model cache
- **frontend/**
   - `src/components/`: React UI components
   - `src/pages/`: Page-level React components
   - `src/services/`: API service modules
   - `public/`: Static files (HTML, icons, manifest)
- **config/**: Setup and environment scripts
- **test/**: Test, evaluation, and visualization scripts
- **vector_search_monitoring/**, **memory_monitoring/**: Monitoring scripts and logs

---

## Notes


## About ProQuest

ProQuest is an advanced, modular platform designed to make the vast knowledge in the UniProt protein database accessible through natural language. As biological databases grow in size and complexity, extracting meaningful insights—especially for queries involving sets of proteins or complex biological relationships—becomes increasingly challenging. ProQuest addresses this by combining large language models (LLMs) and retrieval-augmented generation (RAG) to enable intuitive, accurate, and evidence-grounded exploration of protein data.

**Key Features:**
- **Natural Language Querying:** Users can ask complex biological questions in plain language. ProQuest translates these into structured database queries, removing the need for specialized syntax or deep database expertise.
- **Hybrid Retrieval Pipeline:** The system integrates multiple retrieval strategies—semantic vector search (using protein language model embeddings), keyword-based BM25 ranking, full-text substring search, and sequence similarity search—ensuring that answers are both comprehensive and biologically relevant.
- **Evidence-Grounded Answers:** ProQuest’s RAG module synthesizes information from curated UniProt records, providing responses that are not only accurate but also traceable to their biological sources, minimizing hallucination and maximizing scientific reliability.
- **Scalable and Extensible:** The architecture is modular, supporting new retrieval strategies and easy adaptation to other biological databases.

**System Components:**
- **ProteinSearch:** Converts natural language queries into UniProt-compatible Solr queries using schema-informed prompt engineering and multi-model LLM sampling.
- **SeqSim:** Performs fast, biologically meaningful protein sequence similarity searches using ProtT5 embeddings and Annoy-based nearest-neighbor indexing.
- **ProteinChat:** Aggregates evidence from all retrieval modules and generates natural language answers, grounded in curated protein knowledge.

**Why ProQuest?**
Traditional database interfaces require users to know both the biological context and the technical details of query languages. ProQuest lowers this barrier, making it possible for researchers of all backgrounds to access, interpret, and integrate protein knowledge at scale. Systematic evaluation shows that ProQuest’s hybrid retrieval and RAG approach delivers more accurate, complete, and biologically correct answers than LLMs or database queries alone.

---
For advanced usage, see individual scripts in `config/` and `test/`.
For troubleshooting, check logs and monitoring outputs in the respective folders.

---
  

### Backend recovery for the demo

On the demo host, install the user service after stopping the existing manually
started Uvicorn process. The unit uses the demo checkout at
`~/melike2/PROQUEST/backend` and the Conda environment at
`~/anaconda3/envs/env`. Adjust those paths and `PROQUEST_PROTT5_GPU` in the unit for other hosts.

```sh
mkdir -p ~/.config/systemd/user
install -m 0644 deploy/proquest-backend.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now proquest-backend.service
curl --fail http://127.0.0.1:8000/health
journalctl --user -u proquest-backend.service -f
```

The demo unit loads the model weights from the local Hugging Face cache.
The backend restarts ten seconds after an unexpected exit. The health endpoint
responds after model and index initialization. A user service can also start
at machine boot without an interactive login when the host administrator
enables lingering for the service account. The frontend keeps its existing
backend proxy to port 8000. See [deployment notes](deploy/DEPLOYMENT.md)
for the frontend and tunnel watchdog.

---

## License

ProQuest is free software, released under the [GNU General Public License v3.0](LICENSE) (GPL-3.0). You may use, study, modify and redistribute it under the terms of that license; distributed modified versions must be released under the same license, together with their source code. ProQuest is provided without any warranty; see the [LICENSE](LICENSE) file for the full terms.

Copyright (C) 2024-2026 HUBioDataLab, Hacettepe University.

UniProtKB data used by ProQuest are provided by the UniProt Consortium under the [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/) license. The benchmark data and evaluation results on Zenodo (https://doi.org/10.5281/zenodo.25497596) are also released under CC BY 4.0.
