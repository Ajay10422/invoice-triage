<div align="center">

# 🧾 Invoice Triage

### Multi-Agent Invoice ETL Pipeline on Azure

*Upload any invoice document. Six AI agents do the rest.*

[![Azure Functions](https://img.shields.io/badge/Azure_Functions-Python_3.11-0062ad?logo=azurefunctions&logoColor=white)](https://learn.microsoft.com/en-us/azure/azure-functions/)
[![Azure Service Bus](https://img.shields.io/badge/Azure_Service_Bus-Standard-0078d4?logo=microsoftazure&logoColor=white)](https://learn.microsoft.com/en-us/azure/service-bus-messaging/)
[![OpenAI](https://img.shields.io/badge/Azure_OpenAI-GPT--4o--mini-412991?logo=openai&logoColor=white)](https://learn.microsoft.com/en-us/azure/ai-services/openai/)
[![Bicep](https://img.shields.io/badge/IaC-Bicep-blue?logo=microsoftazure)](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

---

**Drop in a CSV. Or a PDF. Or an image of a receipt.**  
The pipeline extracts it, cleans it, validates it, indexes it, and hands you back interactive charts — all without writing a single line of transformation code.

</div>

---

## What's happening under the hood

When you upload a file, six Azure Functions wake up one after another — each triggered by a message on a Service Bus topic. Every agent does one job, hands its output to the next, and updates a shared state ledger in Table Storage so the frontend can show you live progress.

```
Your file → Blob Storage → Trigger → Extract → Transform → Validate → Save → Chart
                                                                         ↕
                                                               Table Storage (run state)
                                                                         ↕
                                                               Frontend polls /api/runs/{id}
```

No agent calls another directly. They only speak through messages — which means any agent can fail and retry independently without bringing the whole pipeline down.

---

## Architecture

```mermaid
flowchart TD
    User(["👤 User\n(Browser)"])

    subgraph Frontend["Frontend — Vanilla JS"]
        UI["Drag-drop Upload\nLive Progress\nInteractive Charts"]
    end

    subgraph AzureFunctions["Azure Functions — one app per agent"]
        StatusAgent["Status Agent\nHttpTrigger\nPOST /api/runs\nGET /api/runs/{id}"]
        TriggerAgent["Trigger Agent\nBlobTrigger\nuploads container"]
        ExtractAgent["Extract Agent\nServiceBusTrigger\nsubscription: extract"]
        TransformAgent["Transform Agent\nServiceBusTrigger\nsubscription: transform"]
        ValidateAgent["Validate Agent\nServiceBusTrigger\nsubscription: validate"]
        SaveAgent["Save Agent\nServiceBusTrigger\nsubscription: save"]
        ChartAgent["Chart Agent\nServiceBusTrigger\nsubscription: charts"]
    end

    subgraph ServiceBus["Azure Service Bus — Topic: etl-pipeline"]
        SB_Extract["Subscription: extract\nSQL filter: AgentTarget = 'extract'"]
        SB_Transform["Subscription: transform\nSQL filter: AgentTarget = 'transform'"]
        SB_Validate["Subscription: validate\nSQL filter: AgentTarget = 'validate'"]
        SB_Save["Subscription: save\nSQL filter: AgentTarget = 'save'"]
        SB_Charts["Subscription: charts\nSQL filter: AgentTarget = 'charts'"]
    end

    subgraph Storage["Azure Storage"]
        BlobUploads["Blob: uploads\n(raw documents)"]
        BlobProcessed["Blob: processed\n(Parquet files)"]
        BlobCharts["Blob: charts\n(HTML + PNG)"]
        Table["Table: pipelinruns\n(run state ledger)"]
    end

    subgraph AIServices["AI Services"]
        OpenAI["Azure OpenAI\ngpt-4o-mini\nSchema · Transforms · Rules"]
        DI["Document Intelligence\nprebuilt-invoice\nprebuilt-layout\nprebuilt-read"]
        Search["Azure AI Search\nInvoice index\nDuplicate detection"]
    end

    User -->|"drag & drop"| UI
    UI -->|"POST /api/runs\n(multipart upload)"| StatusAgent
    UI -->|"GET /api/runs/{id}\nevery 3s"| StatusAgent

    StatusAgent -->|"uploads file"| BlobUploads
    StatusAgent -->|"reads status"| Table

    BlobUploads -->|"new blob event"| TriggerAgent
    TriggerAgent -->|"creates run record"| Table
    TriggerAgent -->|"publishes ExtractMessage"| SB_Extract

    SB_Extract --> ExtractAgent
    ExtractAgent -->|"CSV / Excel / JSON"| ExtractAgent
    ExtractAgent -->|"PDF / Image"| DI
    ExtractAgent -->|"infer schema"| OpenAI
    ExtractAgent -->|"raw.parquet"| BlobProcessed
    ExtractAgent -->|"publishes TransformMessage"| SB_Transform

    SB_Transform --> TransformAgent
    TransformAgent -->|"generate recipe"| OpenAI
    TransformAgent -->|"transformed.parquet"| BlobProcessed
    TransformAgent -->|"publishes ValidateMessage"| SB_Validate

    SB_Validate --> ValidateAgent
    ValidateAgent -->|"generate rules"| OpenAI
    ValidateAgent -->|"batch duplicate check"| Search
    ValidateAgent -->|"validated.parquet"| BlobProcessed
    ValidateAgent -->|"publishes SaveMessage"| SB_Save

    SB_Save --> SaveAgent
    SaveAgent -->|"upsert documents"| Search
    SaveAgent -->|"summary.json"| BlobProcessed
    SaveAgent -->|"publishes ChartMessage"| SB_Charts

    SB_Charts --> ChartAgent
    ChartAgent -->|"recommend charts"| OpenAI
    ChartAgent -->|"HTML + PNG charts"| BlobCharts
    ChartAgent -->|"charts_manifest.json"| BlobProcessed

    ExtractAgent & TransformAgent & ValidateAgent & SaveAgent & ChartAgent -->|"update status"| Table

    UI -->|"load chart iframes"| BlobCharts
```

---

## How Each Agent Thinks

### Trigger Agent
Wakes up the moment a file lands in the `uploads` blob container. It reads the `x-prompt` metadata tag (your natural language instruction), generates a `run_id`, writes the initial run record to Table Storage, and fires the first Service Bus message. It never touches the file itself.

### Extract Agent
The most format-aware agent. It looks at the file extension first, then falls back to magic-byte detection (the first 8 bytes of any file reliably identify its true type). For structured files (CSV, Excel, JSON, Word tables) it goes straight to pandas. For PDFs and images it calls Azure Document Intelligence with a three-model fallback chain:

```
prebuilt-invoice  →  structured field extraction (vendor, line items, totals)
       ↓ (if empty)
prebuilt-layout   →  generic table extraction from any document
       ↓ (if empty)
prebuilt-read     →  raw text lines as last resort
```

After parsing, it sends a 10-row sample to Azure OpenAI to infer the semantic schema — which columns mean what, what domain this data belongs to. The result is a `DataSchema` object that travels with every message from this point forward.

### Transform Agent
Receives the schema and asks GPT to design a transformation recipe — a JSON list of operation names selected from a hardcoded allow-list. Python then executes those operations deterministically: column renames, type coercions, date normalisation, currency standardisation. **GPT never runs code. It only picks names.**

### Validate Agent
Generates validation rules the same way — JSON selecting from a fixed set of rule types (`not_null`, `range`, `regex`, `unique`, `allowed_values`, `positive_number`, `date_not_future`). It then runs a **single batch query** against AI Search to flag duplicates across the entire dataset (one HTTP call for up to 50 invoice IDs, not one call per row). Rows that fail rules go to a rejected set; the rest proceed.

### Save Agent
Upserts the clean rows into AI Search for future deduplication and querying. Writes a `summary.json` to blob storage, marks the run `COMPLETED` in Table Storage, then publishes to the chart subscription — concurrently with the frontend already showing the user their results.

### Chart Agent
Asks GPT which charts make sense for this data and schema (bar, line, pie, scatter, heatmap). Renders each chart as a self-contained HTML file (interactive, using Plotly CDN) and a static PNG (via kaleido). Both land in the `charts` blob container. The frontend embeds the HTML in iframes.

---

## Supported File Types

| Format | Parser | Notes |
|--------|--------|-------|
| `.csv` | pandas + chardet | Auto-detects encoding (UTF-8, Latin-1, etc.) |
| `.tsv` / `.txt` | pandas | Tab-separated |
| `.xlsx` | pandas + openpyxl | All sheets merged with `_sheet_name` column |
| `.xls` | pandas + xlrd | Legacy Excel format |
| `.json` | pandas + json_normalize | Handles nested JSON and common wrapper keys |
| `.pdf` | Azure Document Intelligence | 3-model fallback chain |
| `.docx` | python-docx | Largest table wins; paragraphs as fallback |
| `.jpg` `.png` `.tiff` `.bmp` | Azure Document Intelligence | Same fallback chain as PDF |

Files without extensions are identified by their magic bytes (first 8 bytes).

---

## Project Structure

```
invoice-triage/
│
├── agents/                         # One folder per agent
│   ├── trigger_agent/
│   │   ├── function.json           # Binding: BlobTrigger on uploads/*
│   │   └── handler.py
│   ├── extract_agent/
│   │   ├── function.json           # Binding: ServiceBusTrigger subscription=extract
│   │   ├── handler.py
│   │   ├── document_parser.py      # Multi-format dispatcher
│   │   └── schema_inferrer.py      # OpenAI schema inference
│   ├── transform_agent/
│   │   ├── handler.py
│   │   ├── recipe_generator.py     # OpenAI → transformation recipe JSON
│   │   └── transformations.py      # Deterministic operation dispatcher
│   ├── validate_agent/
│   │   ├── handler.py
│   │   ├── rule_generator.py       # OpenAI → validation rule JSON
│   │   └── rule_executor.py        # Deterministic rule runner
│   ├── save_agent/
│   │   ├── handler.py
│   │   └── search_uploader.py      # AI Search upsert with batching
│   ├── chart_agent/
│   │   ├── handler.py
│   │   ├── chart_recommender.py    # OpenAI → chart spec JSON
│   │   └── chart_renderer.py       # Plotly HTML + PNG rendering
│   └── status_agent/
│       ├── function.json           # Binding: HttpTrigger
│       └── handler.py              # Upload endpoint + status polling
│
├── shared/                         # Shared utilities (no Azure Functions code here)
│   ├── config.py                   # All env vars in one place with clear errors
│   ├── models.py                   # Pydantic message contracts + PipelineStatus
│   ├── blob_client.py              # Upload/download helpers (cached SDK client)
│   ├── table_client.py             # Run state read/write (cached SDK client)
│   ├── servicebus_client.py        # Publish messages with AgentTarget property
│   ├── search_client.py            # Batch duplicate detection + index operations
│   ├── openai_client.py            # Cached Azure OpenAI client
│   ├── keyvault_client.py          # Key Vault secret retrieval
│   └── telemetry.py                # Application Insights configuration
│
├── frontend/
│   ├── index.html                  # Three-section SPA: upload → progress → results
│   ├── app.js                      # Drag-drop, FormData upload, polling, charts
│   └── styles.css                  # Dark theme, CSS variables, responsive grid
│
├── infra/
│   ├── main.bicep                  # Root template — deploy everything in one command
│   └── modules/
│       ├── storage.bicep           # Storage account + 3 containers + Table
│       ├── servicebus.bicep        # Namespace + topic + subscriptions + SQL filters
│       ├── search.bicep            # AI Search service + index schema
│       ├── functions.bicep         # App Service Plan + 7 Function Apps
│       ├── appinsights.bicep       # Application Insights + Log Analytics workspace
│       └── keyvault.bicep          # Key Vault
│
├── scripts/
│   ├── create_search_index.py      # One-time: create the invoices index in AI Search
│   └── upload_test_csv.py          # Dev helper: upload any file to trigger the pipeline
│
├── tests/
│   ├── unit/                       # Pure-Python tests (no Azure needed)
│   │   ├── test_chart_renderer.py
│   │   ├── test_rule_executor.py
│   │   ├── test_schema_inferrer.py
│   │   └── test_transformations.py
│   ├── integration/
│   │   └── test_full_pipeline.py   # End-to-end test against real Azure resources
│   └── fixtures/
│       └── sample_invoices.csv
│
├── host.json                       # Functions runtime: retry policy, Service Bus options
├── requirements.txt
└── local.settings.json             # ← gitignored, never commit this
```

---

## Getting Started

### Prerequisites

- Python 3.11+
- [Azure CLI](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli)
- [Azure Functions Core Tools v4](https://learn.microsoft.com/en-us/azure/azure-functions/functions-run-local)
- An Azure subscription

### Clone and install

```bash
git clone https://github.com/Ajay10422/invoice-triage
cd invoice-triage

python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Mac / Linux

pip install -r requirements.txt
```

---

## Deploy to Azure

### Step 1 — Log in

```powershell
az login
az account show  # confirm you're on the right subscription
```

### Step 2 — Create resource group and deploy infrastructure

```powershell
az group create --name invoice-triage-rg --location westus2

az deployment group create `
  --resource-group invoice-triage-rg `
  --template-file infra/main.bicep `
  --parameters baseName=invoicetriage environment=dev
```

This single command creates everything: Storage (with containers + Table), Service Bus (topic + subscriptions + SQL filters), AI Search, App Insights, Key Vault, and all 7 Function Apps.

### Step 3 — Create in the Portal (require quota approval)

Two services need manual creation because they require subscription-level quota:

**Azure OpenAI**
- Portal → Create → "Azure OpenAI" → Region: West US 2
- After deploy → Model Deployments → Deploy `gpt-4o-mini`, name it `gpt-4o-mini`
- Copy the **endpoint** and **Key 1** from Keys and Endpoint

**Document Intelligence**
- Portal → Create → "Document Intelligence" → Free tier (F0) → Region: West US 2
- Copy the **endpoint** and **Key 1**

### Step 4 — Pull the generated connection strings

```powershell
# Storage
az storage account show-connection-string \
  --name invoicetriagedevsa --resource-group invoice-triage-rg -o tsv

# Service Bus
az servicebus namespace authorization-rule keys list \
  --resource-group invoice-triage-rg \
  --namespace-name invoicetriage-dev-bus \
  --name PipelineAgents --query primaryConnectionString -o tsv

# AI Search admin key
az search admin-key show \
  --resource-group invoice-triage-rg \
  --service-name invoicetriage-dev-search --query primaryKey -o tsv
```

Fill these into `local.settings.json` (use `.env.example` as a template).

### Step 5 — Create the search index

```powershell
python scripts/create_search_index.py
```

### Step 6 — Deploy the function code

```powershell
$agents = "trigger","extract","transform","validate","save","chart","status"
foreach ($a in $agents) {
    func azure functionapp publish "invoicetriage-dev-$a" --python
}
```

---

## Testing the Pipeline

```powershell
python scripts/upload_test_csv.py `
  --file tests/fixtures/sample_invoices.csv `
  --prompt "Normalize vendor names, convert amounts to USD, flag invoices over 50000"
```

Open `frontend/index.html` in a browser to watch the stages update live.

You can also upload any PDF, Excel, Word, or image file:

```powershell
python scripts/upload_test_csv.py --file invoice.pdf --prompt "Extract line items and flag duplicates"
```

---

## Configuration Reference

All settings live in `local.settings.json` for local dev and in each Function App's **Application Settings** on Azure.

| Setting | Required | Default | Description |
|---------|----------|---------|-------------|
| `STORAGE_CONNECTION_STRING` | ✅ | — | Full Azure Storage connection string |
| `STORAGE_ACCOUNT_NAME` | ✅ | — | Storage account name |
| `UPLOADS_CONTAINER` | | `uploads` | Container for incoming files |
| `PROCESSED_CONTAINER` | | `processed` | Container for Parquet intermediates |
| `CHARTS_CONTAINER` | | `charts` | Container for rendered charts |
| `SERVICEBUS_CONNECTION_STRING` | ✅ | — | Service Bus connection string |
| `SERVICEBUS_NAMESPACE` | ✅ | — | Namespace name (without `.servicebus.windows.net`) |
| `SERVICEBUS_TOPIC` | | `etl-pipeline` | Topic name |
| `AZURE_OPENAI_ENDPOINT` | ✅ | — | Azure OpenAI endpoint URL |
| `AZURE_OPENAI_KEY` | ✅ | — | Azure OpenAI API key |
| `AZURE_OPENAI_DEPLOYMENT` | | `gpt-4o-mini` | Model deployment name — change to swap models |
| `AZURE_OPENAI_API_VERSION` | | `2024-08-01-preview` | OpenAI API version |
| `AZURE_SEARCH_ENDPOINT` | ✅ | — | AI Search endpoint URL |
| `AZURE_SEARCH_KEY` | ✅ | — | AI Search admin key |
| `AZURE_SEARCH_INDEX` | | `invoices` | Index name |
| `DOCUMENT_INTELLIGENCE_ENDPOINT` | ✅ | — | Document Intelligence endpoint |
| `DOCUMENT_INTELLIGENCE_KEY` | ✅ | — | Document Intelligence API key |
| `TABLE_NAME` | | `pipelinruns` | Table Storage table for run state |
| `VALIDATION_PASS_THRESHOLD` | | `0.80` | Minimum pass rate to continue pipeline |
| `MAX_SAMPLE_ROWS` | | `10` | Rows sent to OpenAI for schema inference |
| `CHART_SAS_EXPIRY_HOURS` | | `1` | SAS URL lifetime for chart blobs |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | | — | App Insights telemetry |

> **Swapping models:** Set `AZURE_OPENAI_DEPLOYMENT` to any deployment you have (`gpt-4o`, `gpt-4-turbo`, etc.). No code changes needed.

---

## Cost Estimate

Running in West US 2 with the free AI Search tier:

| Resource | SKU | ~$/month |
|----------|-----|----------|
| App Service Plan (hosts all 7 apps) | B1 Linux | $13 |
| Service Bus | Standard | $10 |
| Azure AI Search | Free | $0 |
| Storage (Blob + Table) | Standard LRS | < $1 |
| Application Insights | Pay-per-use | < $2 |
| Azure OpenAI (gpt-4o-mini) | Pay-per-use | < $2 |
| Document Intelligence | Free F0 | $0 |
| **Total** | | **~$28/month** |

**Save money when not testing:**
```powershell
az group delete --name invoice-triage-rg --yes
```
Re-deploy in ~5 minutes when you need it again — the Bicep handles everything.

---

## Key Design Decisions

**Why Service Bus topics instead of queues?**
Topics with SQL filters let all agents share one topic while still receiving only their own messages. Adding a new agent means adding one subscription — nothing else changes.

**Why Parquet between agents?**
Parquet preserves column types (integers stay integers, dates stay dates) across agent boundaries. JSON would lose that. It's also much smaller than CSV for large datasets.

**Why is LLM output never executed directly?**
GPT returns JSON that selects from hardcoded allow-lists of operation names. Python dispatchers map those names to actual pandas and validation code. There is no `eval()` or `exec()` anywhere — the LLM acts as a planner, not an executor.

**Why `@lru_cache` on every Azure SDK client?**
Azure SDK clients maintain TCP/TLS/AMQP connection pools. Creating one per function invocation throws that away. The `@lru_cache` on zero-argument factory functions makes each client a process-lifetime singleton — warm invocations skip connection setup entirely.

---

## Azure Services — Learning Resources

| Service | Official Docs |
|---------|--------------|
| Azure Functions (Python) | [learn.microsoft.com/azure/azure-functions/functions-reference-python](https://learn.microsoft.com/en-us/azure/azure-functions/functions-reference-python) |
| Azure Service Bus | [learn.microsoft.com/azure/service-bus-messaging](https://learn.microsoft.com/en-us/azure/service-bus-messaging/) |
| Azure Blob Storage | [learn.microsoft.com/azure/storage/blobs](https://learn.microsoft.com/en-us/azure/storage/blobs/) |
| Azure Table Storage | [learn.microsoft.com/azure/storage/tables](https://learn.microsoft.com/en-us/azure/storage/tables/) |
| Azure AI Search | [learn.microsoft.com/azure/search](https://learn.microsoft.com/en-us/azure/search/) |
| Azure Document Intelligence | [learn.microsoft.com/azure/ai-services/document-intelligence](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/) |
| Azure OpenAI | [learn.microsoft.com/azure/ai-services/openai](https://learn.microsoft.com/en-us/azure/ai-services/openai/) |
| Bicep | [learn.microsoft.com/azure/azure-resource-manager/bicep](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/) |

---

<div align="center">

Built with Azure Functions · Service Bus · OpenAI · Bicep

</div>
