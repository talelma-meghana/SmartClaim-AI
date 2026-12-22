# SmartClaim AI

A beginner-friendly Flask demo for insurance claim intake, policy retrieval, a multi-step LangGraph assessment workflow, and human review. AI output is always preliminary. Only an authorized human reviewer can record an approve, reject, or request-documents decision.

This project is an educational prototype. Use synthetic documents for demos; it is not a production claims decision system.

## Architecture

```mermaid
flowchart LR
  Browser[Dashboard] --> API[Flask REST API]
  API --> PDF[PyMuPDF extraction]
  PDF --> OCR[Tesseract OCR fallback]
  API --> DB[(SQLite: claims, documents, assessments, reviews, audit)]
  API --> RAG[Chunk policy pages]
  RAG --> EMB[Sentence Transformers]
  EMB --> FAISS[(FAISS vector index)]
  FAISS --> GEM[Gemini grounded answer]
  API --> GRAPH[LangGraph claim workflow]
  GRAPH --> TOOLS[Extract → Retrieve → Check → Missing docs → Assess]
  TOOLS --> DB
  DB --> REVIEW[Human reviewer]
  REVIEW --> DB
```

## Processing workflow

1. A reviewer uploads policy PDFs. PyMuPDF extracts page text; scanned PDFs use its Tesseract bridge. The RAG service makes overlapping text chunks and keeps each chunk's filename and page number.
2. Sentence Transformers embeds each policy chunk. FAISS stores the vectors in memory and retrieves the nearest excerpts for a question or claim.
3. A reviewer creates a claim and uploads its supporting PDFs. The extracted pages are saved with the claim record so the workflow can read them.
4. `POST /api/claims/{id}/analyze` invokes a compiled LangGraph graph. Its named nodes call the claim extraction, policy search, coverage evidence check, missing document check, and assessment tools. A conditional route marks incomplete or uncertain files for attention. Each step is recorded in the audit history.
5. Gemini drafts a preliminary summary using claim facts and retrieved excerpts. The response includes evidence sources. The status is `pending_review`; AI never writes a final decision.
6. A reviewer examines the facts, assessment, clauses, and audit events, then records `approved`, `rejected`, or `documents_requested`. That reviewer action changes status and is persisted.

```mermaid
stateDiagram-v2
  [*] --> pending_analysis
  pending_analysis --> pending_review: LangGraph assessment
  pending_review --> human_approved: reviewer approves
  pending_review --> human_rejected: reviewer rejects
  pending_review --> pending_documents: reviewer requests documents
  pending_documents --> pending_review: new assessment after documents
```

### Main files

- `run.py`: creates the Flask app, configures uploads, initializes SQLite, registers routes, and retains the original `/api/ask` and `/api/extract` endpoints.
- `app/services/gemini_service.py`: lazy Gemini client, environment-based model/key, structured response mode, failure logging, and process-local token counters.
- `app/services/pdf_service.py` and `ocr_service.py`: PDF validation, page-aware text extraction, and OCR fallback. OCR requires Tesseract installed separately on Windows.
- `app/services/rag_service.py`, `embedding_service.py`, and `vector_store.py`: chunking, sentence embeddings, FAISS retrieval, page/source metadata, and policy-grounded answers.
- `app/agents/claim_workflow.py`: LangGraph state and nodes. It calls the tools in `app/agents/tools.py` and branches uncertain or incomplete files into reviewer attention.
- `app/models/database.py`: SQLite schema and persistence functions for claims, extracted documents, assessments, review decisions, and audit events.
- `app/routes/`: document, claim, review, policy question, and dashboard HTTP endpoints.
- `app/static/`: responsive dashboard and browser-side API calls.

## Run locally (Windows PowerShell / VS Code)

Open the `SmartClaim-AI` folder in VS Code, then run these commands in its integrated PowerShell terminal:

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and set `GEMINI_API_KEY` from Google AI Studio. `GEMINI_MODEL` defaults to `gemini-3.8-flash`; you can select another model available to your account. Keep `.env` private.

For scanned PDFs, install the Tesseract OCR Windows package and set `TESSDATA_PREFIX` to its `tessdata` folder if it is not detected automatically. Selectable-text PDFs do not need OCR.

Start the server:

```powershell
python run.py
```

Open <http://127.0.0.1:5000>. To create or recreate the synthetic sample claim PDF, run `python create_sample_claim.py`. The sample policy is `data/sample_policy.pdf`.

The first RAG use downloads the configured Sentence Transformers model. The FAISS index is built in memory from `data/policies/*.pdf` and the included sample policy on startup/use. Uploaded policies are indexed for the current server process; restart and upload again to re-index them.

## REST API

| Method | Path | Purpose | Success |
|---|---|---|---|
| `GET` | `/` | Dashboard | HTML |
| `POST` | `/api/ask` | Existing general Gemini prompt endpoint (`{"prompt":"..."}`) | `200` |
| `POST` | `/api/extract` | Existing one-step PDF and policy extraction (`file` multipart field) | `200` |
| `POST` | `/api/documents/upload` | Upload a policy (`document_type=policy`) or claim PDF (`document_type=claim`, `claim_id`) | `201` |
| `POST` | `/api/claims` | Create a claim JSON object; `claim_number` required | `201` |
| `GET` | `/api/claims` | List claims | `200` |
| `GET` | `/api/claims/{id}` | Claim, documents, assessment, reviews, audit trail | `200` |
| `POST` | `/api/claims/{id}/analyze` | Run the multi-step agent workflow | `200` |
| `POST` | `/api/policy/ask` | Grounded policy Q&A (`{"question":"..."}`) | `200` |
| `POST` | `/api/claims/{id}/review` | Record human review decision | `200` |
| `GET` | `/api/dashboard` | Counts, claims, and process-local Gemini usage counters | `200` |

Review JSON: `{"decision":"approved|rejected|documents_requested","reviewer":"Name","note":"Reason or requested documents"}`. An assessment must exist before a review can be recorded. Validation errors use `400`, missing claims `404`, duplicate claim numbers `409`, and unavailable Gemini/RAG integrations `503`.

Example claim creation:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5000/api/claims `
  -ContentType 'application/json' `
  -Body '{"claim_number":"CLM-2026-0001","policy_number":"POL-2026-1001","claimant_name":"Rahul Sharma","incident_type":"Hospitalization","requested_amount":42500}'
```

## Tests

Install requirements, then run:

```powershell
pytest -q
```

The tests use generated PDFs and Flask's in-process client; Gemini calls are mocked. They cover valid and invalid PDFs, upload validation, claim intake, human review validation and persistence, policy clause checks, missing documents, and page-aware chunking. Tests that exercise the installed LangGraph or embedding packages may additionally be run after those optional model assets are available.

## Observability and practical limits

- Flask logs errors with stack traces; Gemini calls log failures, latency, and token counts when the SDK returns usage metadata.
- `/api/dashboard` exposes process-local Gemini call/failure/token counters. They reset on restart; the app does not guess billing cost when the provider does not return a usable price.
- Retrieval count, claim workflow steps, failures, status changes, and human decisions are logged. Workflow and reviewer events are persisted in SQLite.
- FAISS index and its metadata are in memory; policy PDF files are retained in the local upload folder, but uploaded policies need re-indexing after a restart.
- OCR depends on a separate Tesseract installation. No private customer documents or API keys are included in the synthetic sample files.
- This local demo has no login or access control. Do not expose it publicly or use real customer information.

## Interview practice

**Why RAG instead of adding the whole policy to every Gemini prompt?** RAG embeds policy chunks and retrieves the few relevant passages. This reduces irrelevant context and lets the answer cite the source filename and page. It also makes it clearer when the indexed policy contains no answer.

**What makes this workflow agentic?** LangGraph keeps a typed claim state and runs separate callable domain tools as named nodes. The graph records tool execution, makes a conditional route based on evidence and missing documents, and then builds an assessment from intermediate results. It is easier to inspect than a single prompt that claims to have done these checks.

**How do you prevent the AI from making final claim decisions?** The assessment schema always sets `human_review_required`, and its only status is `pending_review`. Only the separate reviewer endpoint can store `human_approved`, `human_rejected`, or `pending_documents`.

**How are citations generated?** Every chunk carries document and page metadata alongside its FAISS vector. Retrieval returns that metadata; it is included both in the Gemini context and the JSON `sources` list shown in the dashboard.

**What happens if Gemini or OCR fails?** Gemini exceptions are logged and returned as a service error; the analysis is not silently marked complete. OCR failures explain that Tesseract needs installation/configuration. The UI can still display the claim details and audit history for manual handling.

**What would you improve before production?** Add authentication and authorization, encrypted managed storage, retention controls, persistent/versioned vector indexes, model and retrieval evaluation, stronger document malware checks, retry/rate limits, and a review audit identity backed by the organization’s identity provider.
