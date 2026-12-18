# Multimodal Invoice Processing & UAE FTA Compliance Agent

![Backend CI](https://github.com/TherealArav/agentic_policy_invoice/actions/workflows/ci.yml/badge.svg)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Stateful_HITL-1C3C3C)
![Svelte 5](https://img.shields.io/badge/Svelte_5-Runes-FF3E00?logo=svelte&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

An enterprise-grade, stateful AI pipeline built with **LangGraph**, **FastAPI**, **Docling**, **Google Gemini**, and **Svelte 5**. This system extracts structured financial and line-item data from unstructured vendor PDF invoices, enforces deterministic **UAE Federal Tax Authority (FTA)** and **ERP** compliance guardrails, and uses persistent **Human-in-the-Loop (HITL)** state checkpointing (`AsyncSqliteSaver`) to pause non-compliant invoices for asynchronous Accounts Payable (AP) review.

---

## System Architecture

```mermaid
flowchart LR
    UI["Svelte 5 UI"] -->|"PDF upload"| EX["POST /api/extract"]

    subgraph Agent ["LangGraph agent"]
        P["Parse PDF<br/>(Docling)"] --> E["Extract data<br/>(Gemini)"]
        E --> V{"Validate<br/>FTA & ERP rules"}
        V -->|"pass"| S["Submit to ERP"]
        V -->|"flagged"| H["Paused for<br/>human review"]
        H -->|"approve"| S
    end

    EX --> P
    S --> D(["Done"])
    H -->|"reject"| D
    UI -.->|"POST /api/review"| H
    H <-.->|"checkpoint"| DB[("SQLite")]
```

Uploaded PDFs pass through five LangGraph nodes. Invoices that fail a guardrail pause at `human_review`, and their state is saved to SQLite until a reviewer approves or rejects them from the UI. All runs are traced in LangSmith.

---

## Deterministic UAE FTA & ERP Compliance Guardrails

LLMs excel at unstructured layout extraction but are prone to arithmetic hallucinations. This system enforces a strict **Separation of Concerns**: Google Gemini extracts structured entities into `schemas.py`, while pure Python in `validators.py` enforces seven deterministic accounting and regulatory checks before any invoice reaches the ERP. All money math uses `Decimal` with a `0.05 AED` rounding tolerance:

| Guardrail Rule | Validation Logic | Business & Regulatory Justification |
| :--- | :--- | :--- |
| **1. ERP Vendor Allowlist** | Normalized exact match (case, punctuation and parenthetical descriptions ignored) against the approved vendor list (`DEWA`, `Etisalat`, `Emirates Post`, `Careem Logistics`) | Blocks unauthorized vendors, including look-alike names such as `Dewan Utilities Trading` that a substring match would let through. |
| **2. UAE TRN Format Check** | `re.fullmatch(r"100\d{12}", vendor_trn)` | Enforces the UAE Federal Tax Authority (FTA) Tax Registration Number format (15 digits starting with `100`) required for corporate VAT reclamation. |
| **3. Negative Amount Check** | Subtotal, VAT, total, quantities and unit prices must all be $`\ge 0`$ | Rejects malformed extractions and credit-note style documents submitted as tax invoices. |
| **4. Line-Item Audit** | $`\lvert \mathrm{line\_total} - \mathrm{quantity} \times \mathrm{unit\_price} \rvert \le 0.05`$ per line | Catches a single mis-billed or misread line, even when the subtotal is correct. |
| **5. Subtotal Math Audit** | $`\lvert \mathrm{subtotal} - \sum (\mathrm{quantity} \times \mathrm{unit\_price}) \rvert \le 0.05`$ | Recalculates the subtotal from the line items to catch LLM misreads, smudged digits, or vendor billing errors. |
| **6. UAE 5% VAT Check** | $`\lvert \mathrm{tax\_amount} - (\mathrm{subtotal} \times 0.05) \rvert \le 0.05`$ | Enforces the standard 5% UAE VAT rate within the rounding tolerance. |
| **7. Grand Total Check** | $`\lvert \mathrm{total\_amount} - (\mathrm{subtotal} + \mathrm{tax\_amount}) \rvert \le 0.05`$ | Ensures the amount payable equals subtotal plus VAT. |

*Note: All failed rules accumulate into a pipe-delimited diagnostic string (e.g., `Flagged: Unregistered vendor 'Nova Desert Supplies Est.' | Invalid TRN format '99988877' | Math mismatch... | VAT mismatch... | Total mismatch...`) so human reviewers have complete context. If Gemini returns no usable data, the invoice fails safe to human review with `Extraction failed.`*

---

## Key Engineering Highlights

- **Asynchronous HITL State Persistence (`AsyncSqliteSaver`):** Compiled with `interrupt_before=["human_review"]` and bound to FastAPI's `lifespan` context manager. Flagged invoices freeze execution, release the HTTP connection, and persist their state to `checkpoints.sqlite` under a unique `UUIDv4` `thread_id`—surviving container restarts until an AP clerk approves or rejects the thread.
- **Modular Separation of Concerns (SoC):** Cleanly decoupled into `schemas.py` (Pydantic data contracts), `validators.py` (pure deterministic business logic), `main.py` (LangGraph node & edge orchestration), and `server.py` (FastAPI REST & lifespan layer).
- **Automated CI/CD Testing Pipeline:** Every push and pull request runs two GitHub Actions jobs (`ci.yml`) without consuming LLM tokens. The backend job runs 44 `pytest` tests: `test_validation.py` covers every guardrail, look-alike vendors, rounding tolerance and fail-safe extraction, and `test_api.py` drives the full upload → pause → approve/reject flow through FastAPI against a throwaway SQLite database with Docling and Gemini faked. The frontend job runs `svelte-check`.
- **Layout-Aware Document Parsing (Docling):** Converts complex multi-column PDF layouts and tabular structures into structured Markdown prior to LLM inference.
- **Reactive HITL Frontend (Svelte 5 Runes):** Built with Svelte 5 Runes (`$state`, `$derived`), full-box accessible drag-and-drop zones, UAE tax breakdown cards, and an interactive AP Reviewer toolbar with audit notes. The status banner distinguishes **Paused for Review (Amber)**, **Auto-Approved** and **Manually Approved by AP Reviewer (Green)**, and **Rejected (Red)**.
- **Production Observability (LangSmith):** Full telemetry integration using `@traceable` decorators and custom `RunTree` usage metadata injection (`get_current_run_tree()`) to monitor node latency, prompt/candidate token consumption, and state transitions in real time.

---

## Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Frontend** | Svelte 5 (Runes), Tailwind CSS, Vite | Reactive UI, drag-and-drop file upload, 3-state HITL review banner & UAE tax summary cards |
| **Backend API** | FastAPI, Uvicorn, Python 3.12 | Asynchronous REST API, lifespan connection pooling, multipart stream handling & cleanup |
| **State & Persistence** | LangGraph, `langgraph-checkpoint-sqlite`, `aiosqlite` | Stateful agent orchestration, `interrupt_before` breakpoints, and persistent SQLite checkpointing |
| **Document Parsing** | Docling | Layout-aware PDF table parsing and Markdown serialization |
| **LLM & Contracts** | Google GenAI SDK (`gemini-3.6-flash`), Pydantic | Zero-temperature structured schema extraction (`InvoiceData` & `LineItem`) |
| **Testing & CI/CD** | `pytest`, FastAPI `TestClient`, `svelte-check`, GitHub Actions | Guardrail unit tests, offline end-to-end API/HITL tests, and frontend type checking on every push and PR |
| **Observability** | LangSmith | Distributed tracing, token usage tracking, error rate & latency monitoring |
| **Packaging & Ops** | Docker Compose, `uv`, `pnpm` | Multi-container orchestration and deterministic lockfiles |

---

## Visual Walkthrough

Screenshots from real runs of the [sample invoices](samples/) through Docling, Gemini and the validators.

### Human-in-the-loop flow

| 1. Compliant invoice auto-approved | 2. Unregistered vendor paused for review | 3. Reviewer rejects with audit notes |
| :---: | :---: | :---: |
| ![Auto-approved DEWA invoice](docs/auto_approved_dewa.png) | ![Unregistered vendor paused for human review](docs/flagged_unregistered_vendor.png) | ![Invoice rejected by AP reviewer](docs/rejected_by_reviewer.png) |
| `01_dewa_compliant`: all seven checks pass and the invoice goes straight to the ERP. | `05_unregistered_vendor`: the graph pauses at `human_review` and the thread is checkpointed to SQLite. | The reviewer's note is stored on the thread, and the invoice is blocked from ERP submission. |

### Guardrails catching invoice defects

| Invalid TRN | VAT overcharged (10%) | Line-item mismatch |
| :---: | :---: | :---: |
| ![Invalid TRN flagged](docs/flagged_invalid_trn.png) | ![VAT mismatch flagged](docs/flagged_vat_overcharged.png) | ![Line item mismatch flagged](docs/flagged_line_item_mismatch.png) |
| `07_invalid_trn`: the TRN starts with `200` instead of `100`. | `09_vat_overcharged`: VAT of 67.50 AED is charged on a 675 AED subtotal; 5% is 33.75 AED. | `11_line_item_mismatch`: one line bills 1,850 AED for 8 × 225 AED. The subtotal is correct, so only the per-line audit catches it. |

### Observability

![LangSmith Trace](docs/langsmith.png)

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/extract` | Accepts a `multipart/form-data` PDF (`%PDF-` signature, max 10 MB), creates a `UUIDv4` `thread_id`, and runs the LangGraph pipeline. Returns `status` (`completed` or `paused_for_review`), `thread_id`, `next_step`, `extracted_data`, `vendor_verified`, `needs_review` and `routing_message`. Errors: `400` not a PDF, `413` too large, `500` pipeline failure (details logged on the server, not returned). |
| `POST` | `/api/review/{thread_id}` | Accepts `{"action": "approve" \| "reject", "reviewer_notes": "..."}`. On approval it resumes the thread into `erp_submission` via `ainvoke(None)` and returns `status: approved_and_submitted`. On rejection it ends the thread via `aupdate_state(..., as_node="erp_submission")` and returns `status: rejected`. Errors: `422` malformed thread ID, `404` unknown thread, `400` thread not awaiting review. |

---

## Local Setup & Installation

### Prerequisites
- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** and [`pnpm`](https://pnpm.io/) (or `npm`)
- A **Google Gemini API Key** and **LangSmith API Key**
- **Docker** and **Docker Compose** (Recommended for containerized execution)

### 1. Clone the Repository
```bash
git clone https://github.com/TherealArav/agentic_policy_invoice.git
cd agentic_policy_invoice
```

### 2. Environment Configuration
Navigate to the `backend` directory and configure your environment variables:

```bash
cd backend
cp .env.example .env
```

Open `backend/.env` and populate your credentials (`GEMINI_API_KEY` is also accepted in place of `GOOGLE_API_KEY`):
```env
GOOGLE_API_KEY="your-gemini-api-key-here"
LANGCHAIN_TRACING_V2="true"
LANGCHAIN_API_KEY="your-langsmith-api-key-here"
LANGCHAIN_PROJECT="UAE_Invoice_Agent_Dev"
```

### 3. Run with Docker Compose (Recommended)
Launch the entire stack (FastAPI backend + SvelteKit frontend) with a single command from the project root. Under Compose, the frontend proxies `/api` to the `backend` service (`API_PROXY_TARGET`), and checkpoints are written to `backend/checkpoints.sqlite` on the host through the source bind mount (override the path with `CHECKPOINT_DB_PATH`):

```bash
# Return to the root directory
cd ..

# Build and start the containers in detached mode
docker compose up --build -d
```
- **Frontend UI:** `http://localhost:5173`
- **Backend Swagger Docs:** `http://localhost:8000/docs`

Useful Docker commands:
```bash
# View live container logs
docker compose logs -f

# Stop containers (SQLite checkpoints remain persisted on disk)
docker compose down
```

### 4. Run Locally (Without Docker)

#### Backend Setup
From the `backend` directory, install the locked Python dependencies and start Uvicorn:
```bash
cd backend
uv sync
uv run uvicorn server:app --host 0.0.0.0 --port 8000 --reload
```

#### Frontend Setup
Open a second terminal window, navigate to the `frontend` directory, and start the SvelteKit development server:
```bash
cd frontend
pnpm install
pnpm run dev
```

---

## Running the Automated Test Suite

The backend suite runs offline: Docling and Gemini are replaced with fakes, so no API keys or network are needed. Run it from the `backend` directory:

```bash
cd backend
uv run pytest -v
```

Type-check the frontend from the `frontend` directory:

```bash
cd frontend
pnpm run check
```

### Try it with sample invoices

[`samples/invoices/`](samples/) contains 12 fictitious invoices: four that should auto-approve, and eight that each trigger a specific guardrail. Convert them to PDF and upload them through the UI:

```bash
npx md-to-pdf samples/invoices/*.md
```

[`samples/README.md`](samples/README.md) lists the expected status and routing message for each file.

---

## Project Structure

```text
├── .github/
│   └── workflows/
│       └── ci.yml                 # CI: backend pytest via uv + frontend svelte-check
├── backend/
│   ├── schemas.py                 # Pydantic data contracts (InvoiceData, LineItem)
│   ├── validators.py              # Deterministic UAE FTA (TRN, 5% VAT, math) & ERP rules
│   ├── main.py                    # LangGraph state machine, Docling parser & Gemini node
│   ├── server.py                  # FastAPI lifespan, AsyncSqliteSaver, /extract & /review endpoints
│   ├── tests/
│   │   ├── test_validation.py     # Unit tests for every validation guardrail
│   │   └── test_api.py            # Offline end-to-end API & HITL flow tests
│   ├── pyproject.toml             # Python dependencies & pytest config (uv)
│   ├── uv.lock                    # Deterministic Python lockfile
│   ├── Dockerfile                 # Backend container definition
│   ├── .dockerignore              # Excludes host .venv, caches and SQLite files from the image
│   └── .env.example               # Environment variable template
├── frontend/
│   ├── src/
│   │   └── routes/
│   │       └── +page.svelte       # Svelte 5 UI with Runes, dropzone, HITL banner & tax cards
│   ├── package.json               # Frontend dependencies
│   ├── vite.config.ts             # Vite configuration & /api proxy
│   ├── Dockerfile                 # Frontend container definition
│   └── .dockerignore              # Excludes host node_modules from container context
├── samples/
│   ├── invoices/                  # 12 test invoices (Markdown) + expected.json
│   ├── generate_invoices.py       # Regenerates the invoices from computed values
│   └── README.md                  # Expected outcome per invoice & PDF conversion steps
├── docs/                          # README screenshots
├── docker-compose.yml             # Multi-container orchestration & volume mounts
├── LICENSE                        # MIT License
└── README.md                      # System documentation and architecture overview
```

---

## Security & Reliability Design
- **Strict Checkpoint Deserialization ([`CVE-2026-28277`](https://github.com/advisories/GHSA-g48c-2wqr-h844)):** In LangGraph 1.0.9 and earlier, someone with write access to the checkpoint database could craft a checkpoint that runs code when it is loaded. This project locks a patched release (`1.0.10` or later) and turns on the opt-in `LANGGRAPH_STRICT_MSGPACK` mode, which limits deserialization to an allowlist of known types. `server.py` sets it before LangGraph is imported, because the value is read only once, and a regression test checks that it is active. This is defense in depth: write access to the checkpoint store should still be restricted.
- **Zero-Trust Validation:** Even if the LLM extracts a valid-looking invoice schema, it reaches the ERP automatically only when all seven Python checks pass. Any failed check, or a failed extraction, routes the invoice to human review.
- **Guarded HITL State Transitions:** The `/api/review/{thread_id}` endpoint validates the thread ID as a UUID and checks `snapshot.next` before applying any decision, so a thread that is not awaiting review (for example, one already approved or rejected) gets a `400`.
- **No Internal State Leakage:** Responses expose only public fields. The parsed document text and server file paths never leave the backend, and unexpected errors return a generic message while the full traceback is logged.
- **Hardened Uploads & Ephemeral Files:** Uploads must carry a `%PDF-` signature and stay under 10 MB. They are streamed to a server-generated `tempfile` path (never built from the client filename) and unlinked inside a `finally` block immediately after graph execution.

---

## Known Limitations

- **No reviewer authentication:** anyone who can reach the API and knows a thread ID can approve or reject it. A production deployment needs real reviewer login (for example OAuth/SSO) in front of `/api/review`.
- **Mock ERP:** `erp_submission` records a success message instead of calling a real ERP.
- **Hardcoded vendor allowlist:** approved vendors live in `validators.py` rather than an ERP vendor master table.
- **Review check is not atomic:** two decisions sent at the same instant could both pass the `snapshot.next` check. Fixing this needs a per-thread lock or a version check.

---

## License

Released under the [MIT License](LICENSE).
