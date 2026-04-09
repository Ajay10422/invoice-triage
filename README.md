# Invoice Triage — Multi-Agent ETL Pipeline on Azure

A multi-agent ETL pipeline that accepts invoice documents in any format (CSV, Excel, PDF, Word, JSON, images), processes them through a chain of AI agents, and produces clean data, a validation report, and interactive charts — all on Azure.

---

## What It Does

1. **Upload** any invoice document via a drag-and-drop web UI
2. **Six agents** automatically process it in sequence over Azure Service Bus
3. **Results** appear live in the UI: cleaned data, validation report, interactive charts

```
Upload → [Trigger] → [Extract] → [Transform] → [Validate] → [Save] → [Chart]
                                                                  ↑
                                                            Status polls here
```

Each agent is an independent Azure Function. They communicate by passing messages through a Service Bus topic so no agent directly calls another — they're fully decoupled.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Frontend (Vanilla JS)                    │
│          Drag-drop upload  •  Live progress  •  Charts       │
└──────────────────────┬──────────────────────────────────────┘
                       │ HTTP
              ┌────────▼────────┐
              │  Status Agent   │  ← GET /api/runs/{id}
              │  (HttpTrigger)  │     POST /api/runs (upload)
              └────────┬────────┘
                       │
              ┌────────▼────────┐
              │  Trigger Agent  │  ← BlobTrigger (uploads container)
              └────────┬────────┘
                       │ Service Bus Topic: etl-pipeline
        ┌──────────────┼──────────────┐
        ▼              ▼              ▼
   [extract]      [transform]    [validate]     ← subscriptions
        │              │              │
        └──────────────┼──────────────┘
                       ▼
                   [save] → Azure AI Search
                       │
                   [charts] → Blob Storage (HTML + PNG)
```

**State ledger:** Azure Table Storage tracks every run's status so the frontend can poll it.

---

## Supported Document Types

| Format | How it's parsed |
|--------|----------------|
| CSV / TSV | pandas `read_csv` with auto encoding detection |
| Excel (xlsx, xls) | pandas `read_excel` — all sheets merged |
| JSON | `json_normalize` with common wrapper key detection |
| PDF | Azure Document Intelligence (`prebuilt-invoice` → `prebuilt-layout` → `prebuilt-read`) |
| Word (docx) | python-docx — tables first, paragraphs as fallback |
| Images (jpg, png, tiff, bmp) | Azure Document Intelligence |

---

## Azure Services Used

| Service | Purpose |
|---------|---------|
| Azure Functions (Python 3.11) | One function app per agent |
| Azure Service Bus (Standard) | Message routing between agents via topic + subscriptions |
| Azure Blob Storage | Incoming documents, Parquet intermediates, chart outputs |
| Azure Table Storage | Run state ledger (status, row counts, chart URLs) |
| Azure AI Search | Duplicate detection + full-text search over processed invoices |
| Azure Document Intelligence | PDF and image parsing |
| Azure OpenAI | Schema inference, transformation recipe generation, validation rules |
| Application Insights | Distributed tracing across all agents |
| Key Vault | Secret storage (production) |

---

## Project Structure

```
invoice-triage/
├── agents/
│   ├── trigger_agent/      # BlobTrigger — starts the pipeline on upload
│   ├── extract_agent/      # Parses any document format → Parquet
│   ├── transform_agent/    # Cleans and normalises data via LLM recipe
│   ├── validate_agent/     # Applies validation rules, flags duplicates
│   ├── save_agent/         # Upserts to AI Search, writes summary JSON
│   ├── chart_agent/        # Generates Plotly charts (HTML + PNG)
│   └── status_agent/       # HTTP API for frontend polling
├── shared/
│   ├── config.py           # All env var config in one place
│   ├── models.py           # Pydantic message contracts between agents
│   ├── blob_client.py      # Blob Storage helpers
│   ├── table_client.py     # Table Storage run-state helpers
│   ├── servicebus_client.py# Service Bus publish/consume helpers
│   ├── search_client.py    # AI Search helpers (batch duplicate detection)
│   └── openai_client.py    # Azure OpenAI client singleton
├── frontend/
│   ├── index.html          # Single-page app (no framework, no build step)
│   ├── app.js              # Drag-drop upload, status polling, chart display
│   └── styles.css          # Dark theme, responsive layout
├── infra/
│   ├── main.bicep          # Root Bicep template — deploys everything
│   └── modules/            # Storage, Service Bus, Search, Functions, etc.
├── scripts/
│   ├── create_search_index.py  # One-time: create the AI Search index
│   └── upload_test_csv.py      # Dev helper: upload a file to trigger pipeline
├── tests/
│   ├── unit/               # Unit tests for chart renderer, rule executor, etc.
│   └── integration/        # End-to-end pipeline test
├── host.json               # Functions runtime config (retry policy, Service Bus)
├── requirements.txt        # Python dependencies
└── local.settings.json     # Local dev settings (gitignored — never commit)
```

---

## Prerequisites

- Python 3.11+
- [Azure CLI](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli)
- [Azure Functions Core Tools v4](https://learn.microsoft.com/en-us/azure/azure-functions/functions-run-local)
- An Azure subscription

---

## Local Setup

```bash
git clone https://github.com/Ajay10422/invoice-triage
cd invoice-triage

python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Mac/Linux

pip install -r requirements.txt
```

Copy `.env.example` to `local.settings.json` and fill in your values (see **Configuration** below).

---

## Deploy to Azure

### 1 — Log in and create a resource group

```powershell
az login
az group create --name invoice-triage-rg --location westus2
```

### 2 — Deploy all infrastructure with Bicep (~5 min)

```powershell
az deployment group create `
  --resource-group invoice-triage-rg `
  --template-file infra/main.bicep `
  --parameters baseName=invoicetriage environment=dev
```

This creates: Storage (with containers + table), Service Bus (topic + subscriptions + SQL filters), AI Search, App Insights, Key Vault, and all 7 Function Apps on a single App Service Plan.

### 3 — Create manually in the Portal (require quota approval)

- **Azure OpenAI** — deploy `gpt-4o-mini` in the same region
- **Document Intelligence** — Free tier (F0) is enough for testing

### 4 — Get connection strings

```powershell
az storage account show-connection-string --name <storage-name> --resource-group invoice-triage-rg -o tsv
az servicebus namespace authorization-rule keys list --resource-group invoice-triage-rg --namespace-name <bus-name> --name PipelineAgents --query primaryConnectionString -o tsv
az search admin-key show --resource-group invoice-triage-rg --service-name <search-name> --query primaryKey -o tsv
```

### 5 — Create the search index

```powershell
python scripts/create_search_index.py
```

### 6 — Deploy the function code

```powershell
func azure functionapp publish invoicetriage-dev-trigger --python
func azure functionapp publish invoicetriage-dev-extract --python
func azure functionapp publish invoicetriage-dev-transform --python
func azure functionapp publish invoicetriage-dev-validate --python
func azure functionapp publish invoicetriage-dev-save --python
func azure functionapp publish invoicetriage-dev-chart --python
func azure functionapp publish invoicetriage-dev-status --python
```

---

## Testing the Pipeline

Upload a file and watch the pipeline run:

```powershell
python scripts/upload_test_csv.py `
  --file tests/fixtures/sample_invoices.csv `
  --prompt "Normalize vendor names, convert amounts to USD, flag duplicates"
```

Open the frontend (`frontend/index.html`) in a browser and watch the stages progress live.

---

## Configuration

All settings go in `local.settings.json` for local dev and in each Function App's **Application Settings** for Azure.

| Setting | Description |
|---------|-------------|
| `STORAGE_CONNECTION_STRING` | Azure Storage connection string |
| `STORAGE_ACCOUNT_NAME` | Storage account name |
| `SERVICEBUS_CONNECTION_STRING` | Service Bus connection string |
| `SERVICEBUS_NAMESPACE` | Service Bus namespace name (without `.servicebus.windows.net`) |
| `SERVICEBUS_TOPIC` | Topic name — default: `etl-pipeline` |
| `AZURE_OPENAI_ENDPOINT` | Azure OpenAI endpoint URL |
| `AZURE_OPENAI_KEY` | Azure OpenAI API key |
| `AZURE_OPENAI_DEPLOYMENT` | Model deployment name — default: `gpt-4o-mini` |
| `AZURE_OPENAI_API_VERSION` | API version — default: `2024-08-01-preview` |
| `AZURE_SEARCH_ENDPOINT` | AI Search endpoint URL |
| `AZURE_SEARCH_KEY` | AI Search admin key |
| `AZURE_SEARCH_INDEX` | Index name — default: `invoices` |
| `DOCUMENT_INTELLIGENCE_ENDPOINT` | Document Intelligence endpoint URL |
| `DOCUMENT_INTELLIGENCE_KEY` | Document Intelligence API key |
| `TABLE_NAME` | Table Storage table name — default: `pipelinruns` |
| `VALIDATION_PASS_THRESHOLD` | Fraction of rows that must pass validation — default: `0.80` |
| `MAX_SAMPLE_ROWS` | Rows sent to OpenAI for schema inference — default: `10` |
| `CHART_SAS_EXPIRY_HOURS` | SAS URL validity for chart blobs — default: `1` |

> **Switching models:** Change `AZURE_OPENAI_DEPLOYMENT` to any model you have deployed (e.g. `gpt-4o`, `gpt-4-turbo`) — no code changes needed.

---

## Cost Estimate (West US 2)

| Resource | SKU | ~Cost/month |
|----------|-----|-------------|
| App Service Plan (all 7 apps) | B1 | $13 |
| Service Bus | Standard | $10 |
| AI Search | Free | $0 |
| Storage | Standard LRS | < $1 |
| App Insights | Pay-per-use | < $2 |
| Azure OpenAI (gpt-4o-mini) | Pay-per-use | < $2 |
| Document Intelligence | Free F0 | $0 |
| **Total** | | **~$28/month** |

To avoid idle costs when not testing:
```powershell
az group delete --name invoice-triage-rg --yes
```
Re-deploy with the Bicep command in Step 2 when needed (~5 min).

---

## How the Agents Communicate

Each agent publishes a message to the same Service Bus **topic** (`etl-pipeline`) with a custom property `AgentTarget` set to the name of the next agent. Each subscription has a **SQL filter** that only delivers messages where `AgentTarget` matches — so the extract subscription only receives `AgentTarget = 'extract'` messages, and so on. No agent needs to know the address of the next one.

---

## LLM Safety

GPT never executes arbitrary code. It returns JSON selecting operation names from hardcoded allow-lists. Python dispatchers map those names to actual pandas/validation logic. There is no `eval()` or `exec()` anywhere in the codebase.
