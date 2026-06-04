# CLAUDE.md - Semantic Search Next

> **Purpose**: Project-specific context for Claude Code sessions. This file is gitignored.
>
> **Scope:** project-specific decisions, invariants, and gotchas only. General engineering, security, language, and testing standards are handled globally and are not restated here.

---

## Project Overview

**Type**: Full-stack RAG application with hybrid search, AI answers, and LLM-as-Judge evaluation
**Frontend**: Next.js 15 + TypeScript + Tailwind CSS + Shadcn/ui
**Backend**: FastAPI + SQLAlchemy 2.0 + PostgreSQL + ChromaDB
**Embeddings**: OpenAI, Ollama, Jina, Voyage, Cohere (configurable)
**LLM Providers**: OpenAI, Anthropic, Ollama (for answers & evaluation)
**Reranker**: Jina (local) / Cohere (cloud)
**Status**: Feature-complete with multi-provider support

---

## Quick Start Commands

```bash
# Start infrastructure
docker-compose up -d
docker run -d --name chromadb -p 8000:8000 chromadb/chroma

# Backend (port 8080)
cd backend && source .venv/bin/activate
uvicorn app.main:app --reload --port 8080

# Frontend (port 3000)
cd frontend && npm run dev

# Linting
cd backend && ruff check app/
cd frontend && npm run lint
```

---

## Architecture

```
semantic-search-next/
├── backend/
│   ├── app/
│   │   ├── api/v1/           # REST endpoints (collections, documents, search, analytics, settings)
│   │   ├── core/             # Business logic
│   │   │   ├── hybrid_retriever.py   # RRF fusion (BM25 + semantic)
│   │   │   ├── vector_store.py       # ChromaDB operations
│   │   │   ├── reranker.py           # Jina/Cohere reranking
│   │   │   ├── qa_chain.py           # RAG answer generation
│   │   │   └── answer_verifier.py    # Citation verification
│   │   ├── db/               # SQLAlchemy models & repositories
│   │   ├── services/
│   │   │   └── retrieval.py  # HybridSearchService + BM25 cache
│   │   └── prompts/          # Externalized YAML prompts
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/              # Next.js pages (/, /collections, /documents/[id], /analytics, /settings)
│   │   ├── components/       # React components (search/, collections/, documents/, ui/)
│   │   ├── hooks/            # TanStack Query hooks
│   │   └── lib/api/          # API client
│   └── package.json
└── docs/
    ├── ARCHITECTURE.md       # Detailed system design
    └── INFRASTRUCTURE.md     # Setup guide
```

---

## Critical Patterns & Pitfalls

### 1. ChromaDB Metadata Filtering (CRITICAL)

ChromaDB requires explicit operators - direct equality **silently fails**:

```python
# WRONG - returns incorrect results silently
where = {"collection_id": "abc-123"}

# CORRECT - use explicit $eq operator
where = {"collection_id": {"$eq": "abc-123"}}

# Multiple values
where = {"document_id": {"$in": ["doc-1", "doc-2"]}}

# Compound filters
where = {
    "$and": [
        {"collection_id": {"$eq": "col-123"}},
        {"document_id": {"$eq": "doc-456"}}
    ]
}
```

### 2. Score Normalization

All scores must be normalized to 0-1 before combining:

```python
# Semantic score: already 0-1 (cosine similarity)
# BM25 score: normalize with min-max scaling
# Rerank score: already 0-1 from cross-encoder
# Final score: 0-1, converted to 0-100% for display

# ALWAYS verify: 0 <= score <= 1 before display
relevance_percent = int(final_score * 100)
```

### 3. Data Synchronization (PostgreSQL + ChromaDB)

Operations must keep both systems in sync:

```python
# On document upload:
1. Create PostgreSQL record
2. Chunk document
3. Insert chunks to ChromaDB
4. Update chunk_count in PostgreSQL
# If step 3 fails, rollback step 1

# On collection delete:
1. Delete all chunks from ChromaDB (by collection_id filter)
2. Delete documents from PostgreSQL (cascade)
3. Delete collection from PostgreSQL
# ChromaDB cleanup MUST happen first to avoid orphans
```

### 4. BM25 Cache Invalidation

The BM25 index is cached per-collection. Invalidate on:
- Document upload
- Document deletion
- Collection deletion

```python
# In retrieval.py
self._bm25_cache.pop(collection_id, None)
```

### 5. Rerank Score Priority

When reranker is enabled, use rerank_score as final_score:

```python
if use_reranker and result.scores.rerank_score is not None:
    result.scores.final_score = result.scores.rerank_score
else:
    result.scores.final_score = rrf_score
```

---

## Key Files to Understand

| File | Purpose | Why Important |
|------|---------|---------------|
| `backend/app/services/retrieval.py` | HybridSearchService | Orchestrates all search logic |
| `backend/app/core/hybrid_retriever.py` | RRF fusion | Score combination logic |
| `backend/app/core/vector_store.py` | ChromaDB wrapper | All vector operations |
| `backend/app/api/v1/search.py` | Search endpoint | Request/response handling |
| `frontend/src/components/search/search-results.tsx` | Results display | Score rendering, low-confidence toggle |

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/v1/search` | Execute search with optional AI answer |
| `GET/POST` | `/api/v1/collections` | List/Create collections |
| `DELETE` | `/api/v1/collections/{id}` | Delete collection (cascades to ChromaDB) |
| `POST` | `/api/v1/collections/{id}/documents` | Upload document |
| `DELETE` | `/api/v1/documents/{id}` | Delete document |
| `GET` | `/api/v1/analytics/stats` | Search analytics |
| `GET/PATCH` | `/api/v1/settings` | App settings |
| `GET` | `/api/v1/settings/validate` | Proactive configuration validation |
| `GET` | `/api/v1/settings/llm-models` | Available LLM models by provider |
| `POST` | `/api/v1/evals/run` | Run LLM-as-Judge evaluation on search |
| `GET` | `/api/v1/evals` | List evaluation history |
| `GET` | `/api/v1/evals/{id}` | Get evaluation details |

---

## Search Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `query` | string | required | Search query |
| `collection_id` | UUID | null | Scope to collection |
| `preset` | string | "balanced" | high_precision / balanced / high_recall |
| `top_k` | int | 10 | Results to return |
| `alpha` | float | 0.5 | Semantic weight (0=BM25 only, 1=semantic only) |
| `use_reranker` | bool | true | Enable cross-encoder reranking |
| `generate_answer` | bool | false | Generate RAG answer |
| `answer_style` | string | "detailed" | concise / detailed / technical / conversational |
| `min_score_threshold` | float | 0.35 | Low-confidence cutoff |

---

## Settings Page UX

The Settings page (`/settings`) includes several user-friendly features:

### Proactive Validation
- `/settings/validate` endpoint checks configuration on page load
- Validates: DB connection, ChromaDB, API keys, provider configurations
- Shows warnings/errors before user tries to use features

### Provider Availability
- `/settings/llm-models` returns available providers based on API keys
- Dropdowns show which providers are available vs unavailable
- Unavailable providers show "API key not configured" note
- Ollama always shows as available (checked at runtime)

### Dynamic Model Selection
- Model dropdown filters based on selected provider
- Prevents invalid provider/model combinations
- Shows recommended models for each provider

### Answer Style Options
| Style | Description |
|-------|-------------|
| `concise` | Brief, to-the-point answers |
| `detailed` | Comprehensive with full context |
| `technical` | Precise technical language |
| `conversational` | Friendly, accessible tone |

---

## LLM-as-Judge Evaluation

The evaluation system assesses search result quality using LLM-as-Judge:

### Evaluation Criteria
- **Relevance**: How well results match the query
- **Completeness**: Coverage of query aspects
- **Context Quality**: Usefulness of retrieved chunks
- **Answer Quality**: If AI answer was generated

### Evaluation Flow
```
Search Results → LLM Judge → Scores (0-100) → Stored in DB
```

### Key Files
| File | Purpose |
|------|---------|
| `backend/app/api/v1/evals.py` | Evaluation endpoints |
| `backend/app/core/evaluator.py` | LLM-as-Judge logic |
| `frontend/src/components/evals/` | Eval UI components |

---

## Common Bugs to Watch For

| Bug | Symptom | Cause | Fix |
|-----|---------|-------|-----|
| Orphan chunks | Old results after delete | ChromaDB not cleaned | Delete chunks before PostgreSQL |
| Stale BM25 results | New docs not found | Cache not invalidated | Invalidate on upload/delete |
| Scores > 100% | Invalid percentages | Raw scores not normalized | Clamp to 0-1 before display |
| Wrong result order | Best not first | final_score not set from rerank | Use rerank_score when enabled |
| Silent filter fail | Wrong results | Missing `$eq` operator | Always use explicit operators |

---

## Testing Philosophy

**Quality over quantity.** Most bugs were found through manual testing of integration points.

Priority tests:
1. **Search Quality** - Does relevant content rank first?
2. **Score Integrity** - Are scores normalized and ordered?
3. **Data Lifecycle** - Do deletes cascade properly?
4. **Preset Behavior** - Do presets change results as expected?

Avoid: Mock-heavy unit tests that test nothing real.

---

## Environment Variables

### Backend (.env)
```
# API Keys (configure providers you want to use)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
COHERE_API_KEY=...
JINA_API_KEY=...
VOYAGE_API_KEY=...

# Infrastructure
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=semantic_search
CHROMA_HOST=localhost
CHROMA_PORT=8000

# Ollama (local, no API key needed)
OLLAMA_BASE_URL=http://localhost:11434

DEBUG=false
```

### Frontend (.env.local)
```
NEXT_PUBLIC_API_URL=http://localhost:8080/api/v1
NEXT_PUBLIC_DEBUG=false
```

---

## GitHub Repository

**URL**: https://github.com/shrimpy8/semantic-search-next
**Branch**: main
**License**: MIT

---

*Last Updated: 2026-06-03*

---

## Security Patterns Learned (2026-06-03)

Lessons from SSN-01 through SSN-06 (see `docs/HIGH_PRIORITY_REVIEW_2026-06-03.md`).

### 1. Admin guard covers ALL mutations — create, update, AND delete

When applying an auth dependency to mutating endpoints, apply it to the complete mutation surface: `POST` (create), `PATCH` (update), and `DELETE`. Guarding only delete while leaving create/update open means an attacker can still modify data.

**Rule**: When you add an auth guard to one route in a resource file, immediately grep the file for all other HTTP method handlers (`POST`, `PUT`, `PATCH`, `DELETE`) and apply the same guard to every mutation route before marking done.

**What happened**: `require_local_admin` was applied to collection delete and document delete/upload, but `POST /collections` and `PATCH /collections/{collection_id}` were initially left unguarded. Caught in first-pass verification.

### 2. Injection detection runs BEFORE answer generation, never after

Scanning retrieved chunks for injection patterns after the LLM has already used them is warning-only and provides no protection. Move chunk injection scanning before `_build_answer_context()`.

**Rule**: Suspicious high-confidence chunks must be excluded from answer context and tracked in a separate list (e.g., `suspicious_high_indices`). They may still appear in raw search results with `injection_warning=True` for user transparency. Never pass unscanned or flagged chunks into the LLM prompt.

### 3. Streaming uploads must stay single-pass

The pattern `stream → temp file → f.read() → bytes → second temp file` defeats the purpose of streaming. A 50 MB upload limit enforced at streaming time can still cause a 50 MB heap allocation per request if the file is read back into memory afterward.

**Rule**: `process_and_index_document()` must accept `temp_path: str`, not `bytes`. Pass the streamed temp file path directly to `PyPDFLoader`/`TextLoader`. One temp file created, one cleanup point in `finally`.

### 4. File type validation requires magic bytes, not just extension

Extension checks are trivially spoofed by renaming. Validate file content after streaming completes and before document record creation.

**Rule**:
- PDFs must start with `%PDF-` (check first 5 bytes of the temp file).
- `.txt` and `.md` must decode as valid UTF-8 within a sample window (e.g., first 1024 bytes).
- Reject binary files renamed to text extensions with HTTP 400 before handing to loaders.
- Perform content sniffing in a dedicated `validate_file_content(file_path, extension)` function called in the upload handler.

### 5. Provider/model changes to paid services require explicit confirmation

`PATCH /settings` that switches `answer_provider` or `eval_judge_provider` from a local/disabled provider (`ollama`, `disabled`) to a cloud provider (`openai`, `anthropic`, `cohere`, `voyage`) must require `confirm_cost_change=true` in the request body.

**Rule**: Cost-increasing changes must never be silent. If the field is absent or `false`, return HTTP 400 with a clear message. Strip `confirm_cost_change` from the payload before writing to the DB — it is a request-time guard, not a persisted field.

### 6. Search analytics must default to metadata-only capture

Raw query text, retrieved chunk content, and generated answers are sensitive. Storing them by default creates a second persistence surface beyond the document index itself.

**Rule**: Default `SearchQuery` rows must store only: latency, result counts, collection ID, retrieval method, and relevance scores. Substitute a `[length=N]` placeholder for `query_text`. Omit chunk content and `generated_answer` entirely. Full raw payload capture is opt-in via `CAPTURE_EVAL_PAYLOADS=true` environment variable. Gate every analytics write behind this flag — not just the query, but chunk content and generated answers too.
