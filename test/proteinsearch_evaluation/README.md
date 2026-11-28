# ProteinSearch evaluation (revision, UniProtKB release 2026_04)

This folder contains the benchmark, code and results of the strict ProteinSearch evaluation reported in the
revised manuscript (Section 2.2.1, Section 3.1, Table 1, Figure 2, Supplementary Data S2 and Table S2).

## Benchmark
`benchmark_audited.csv` lists the 120 questions (51 simple, 50 complex, 19 curator) provided by the UniProt
Protein Function Development team, with the original and the audited (revised) question and reference query, the
type of change and the number of entries returned by the revised reference in release 2026_04.
`benchmark_audit.py` documents the audit.

## Prompt
The revised prompt is `backend/src/prompt_v2.py` (`generate_solr_query_v2`). The backend uses it by default; set
the environment variable `PROTEINSEARCH_PROMPT_VERSION=v1` to restore the original prompt (`backend/src/prompt.py`).

## Running
All models are called through OpenRouter (`OPENROUTER_API_KEY` must be set).

    python run_proteinsearch.py <openrouter-model-id>        # ProteinSearch, up to 10 attempts per question
    python base_llm_baseline.py <openrouter-model-id> 1,2,...,120 out.jsonl   # without the ProteinSearch prompt, 1 attempt
    python score_proteinsearch.py benchmark_audited.csv attempts.jsonl > scored.csv

Scoring obtains |G|, |R| and |G ∩ R| from the UniProt REST API (the intersection as the count of `(G) AND (R)`),
and computes precision, recall, F1, equivalence (identical result sets) and near-equivalence (F1 >= 0.9).
`validate_intersections.py` checks the count-based intersection against downloaded accession lists
(346/346 exact agreements). `wp2_stats.py` produces the per-model summary, the first-attempt/base-LLM comparison,
cumulative curves and the cost table.

## Results (`results/`)
- `proteinsearch_v2_all_attempts_scored.csv`: every attempt of six models with the revised prompt
- `base_llm_scored.csv`: base LLMs, raw output
- `proteinsearch_v2_first_attempt_extracted_scored.csv`, `base_llm_extracted_scored.csv`: first attempt and base LLM
  after the deterministic query extraction (first code block, else first line) used for Figure 2C
- `proteinsearch_v1_original_prompt_all_attempts_scored.csv`: the same benchmark with the original prompt (error analysis)
- `intersection_validation.csv`
- `Supplementary_File_ProteinSearch_Benchmark_and_Results.xlsx`: all of the above in one workbook

Models (accessed 28 November 2026): openai/gpt-5-mini, google/gemini-3-flash-preview, deepseek/deepseek-r1-0528,
meta-llama/llama-4-maverick, mistralai/mistral-small-2603, mistralai/codestral-2508.
