# 13 — AI Engineering: MCP, Agents, RAG, Models, AI Infrastructure

---

## 1. MCP server
```
mcp-server/
├── package.json (TS SDK)  or  pyproject.toml (Python SDK / FastMCP)
├── src/
│   ├── server.ts                # create server, register capabilities, pick transport
│   ├── transports/              # stdio (local) and Streamable HTTP (remote)
│   ├── tools/                   # one file per tool: schema (zod/pydantic) + handler + permission check
│   │   ├── search_invoices.ts
│   │   └── create_invoice.ts
│   ├── resources/               # read-only data exposed as resources
│   ├── prompts/                 # reusable prompt templates
│   ├── auth/                    # OAuth 2.1 resource-server logic for remote servers (token audience checks)
│   ├── clients/                 # wrappers for the downstream APIs you expose
│   └── config.ts
├── tests/                       # tool handler tests + MCP Inspector scripts
├── manifest.json                # if shipping as a desktop extension (.mcpb)
└── README.md                    # tools list, required scopes, setup per client
```
**Rules:** narrow tools with precise descriptions; validate every argument; enforce the *user's* permissions; no token passthrough; rate limits and audit logs per call; local servers don't open network ports.

## 2. Agent application
```
agent/
├── src/agent/
│   ├── app.py                   # entry: API/worker/CLI that runs the agent
│   ├── agents/                  # agent definitions: system prompt, model, tools, limits
│   │   ├── support_agent.py
│   │   └── prompts/             # versioned prompt files (.md / .jinja)
│   ├── tools/                   # Python/TS functions exposed as tools (+ MCP client connections)
│   ├── workflows/               # deterministic graphs/steps when the flow is known (LangGraph, plain code)
│   ├── memory/                  # conversation store, long-term memory, summarisation
│   ├── guardrails/              # input/output checks, confirmation gates for risky actions
│   ├── llm/                     # provider client wrapper: retries, fallbacks, cost tracking, caching
│   └── observability/           # tracing (OpenTelemetry GenAI conventions, Langfuse)
├── evals/
│   ├── datasets/                # real tasks with expected outcomes
│   ├── graders/                 # exact/rubric/model-graded
│   └── run_evals.py             # gate for every prompt/model change
├── tests/
└── configs/                     # model choices, budgets, max steps, tool allow-lists per env
```
**Rules:** prompts and evals are code (versioned, reviewed); bounded loops and budgets; human confirmation for consequential actions; every run traced.

## 3. RAG system
```
rag/
├── ingestion/
│   ├── connectors/              # Google Drive, S3, Notion, DB, web crawler
│   ├── parsers/                 # PDF, DOCX, HTML, tables (unstructured, docling)
│   ├── chunking/                # structure-aware chunking + metadata (tenant, ACL, source, date)
│   ├── embedding/               # embedding model client, batching, versioning
│   └── pipeline.py              # incremental: new/changed/deleted docs
├── index/
│   ├── schema.py                # vector + keyword fields, metadata filters
│   └── migrations/              # re-embedding plans when the embedding model changes
├── retrieval/
│   ├── hybrid.py                # BM25 + vector, fusion
│   ├── rerank.py                # cross-encoder / rerank API
│   ├── filters.py               # tenant + permission filtering (mandatory)
│   └── query_rewrite.py
├── generation/
│   ├── prompts/                 # answer prompt with citation format
│   ├── answer.py                # context assembly, token budgeting, "I don't know" path
│   └── citations.py
├── api/                         # chat/search endpoints, streaming
├── evals/                       # retrieval metrics (recall@k, MRR) + answer faithfulness/relevance
└── infra/                       # pgvector / vector DB, workers, schedules
```

## 4. Model training repo (foundation / fine-tuned LLMs)
```
llm-training/
├── data/
│   ├── sources/                 # source registries, licences, provenance
│   ├── pipelines/               # crawl → extract → dedupe (MinHash) → quality filters → PII removal → tokenise
│   ├── mixtures/                # dataset mixture configs (weights per source)
│   └── tokenizer/               # train/extend tokenizer
├── model/
│   ├── architecture/            # transformer blocks, attention variants, MoE
│   └── configs/                 # size presets: 1B, 7B, 70B…
├── training/
│   ├── pretrain/                # distributed training (FSDP/DeepSpeed/Megatron), checkpointing, resumption
│   ├── sft/                     # supervised fine-tuning
│   ├── preference/              # RLHF/DPO/RL from verifiable rewards
│   └── launch/                  # SLURM/Kubernetes job templates, cluster configs
├── evaluation/
│   ├── benchmarks/              # capability evals
│   ├── safety/                  # red-team, refusal, bias, dangerous-capability evals
│   └── harness/                 # lm-eval-harness / Inspect configs
├── checkpoints/ (object storage, not git)
├── export/                      # safetensors, quantisation (GPTQ/AWQ/GGUF), model cards
└── docs/                        # data cards, model cards, training reports
```

## 5. AI infrastructure — your own ChatGPT/Claude-style platform
Usually several repos (or one monorepo) owned by different teams:
```
ai-platform/
├── inference/
│   ├── serving/                 # vLLM / SGLang / TensorRT-LLM deployments, model configs
│   ├── router/                  # model routing, load balancing across GPU pools, KV-cache aware
│   ├── autoscaler/              # GPU capacity, queue-depth based scaling
│   └── batch/                   # offline batch inference jobs
├── gateway/                     # public API: auth (API keys/OAuth), rate limits, quotas, billing metering, streaming (SSE)
│   ├── api/                     # /v1/messages-style endpoints, OpenAPI spec
│   ├── policy/                  # usage policy enforcement, safety classifiers in the request path
│   └── accounting/              # token counting → usage events → billing
├── apps/
│   ├── chat-web/                # chat UI (Next.js): conversations, file upload, artifacts, sharing
│   ├── mobile/
│   └── console/                 # developer console: keys, usage, playground
├── services/
│   ├── conversations/           # conversation & message storage
│   ├── files/                   # uploads, parsing, virus scanning, retention
│   ├── tools/                   # web search, code execution sandbox, MCP connectors
│   ├── memory/                  # user memory with privacy controls
│   ├── retrieval/               # projects/knowledge-base RAG
│   └── identity/                # users, orgs, SSO/SCIM, roles
├── safety/
│   ├── classifiers/             # input/output moderation models
│   ├── abuse-detection/         # account-level abuse signals
│   └── trust-and-safety-tools/  # review queues
├── training/ (see §4)  evals/ (shared eval service + dashboards)
├── data/                        # feedback collection, consented logging pipelines, privacy controls
├── observability/               # tracing, GPU metrics, cost dashboards
└── infra/
    ├── clusters/                # Kubernetes GPU clusters, node pools, schedulers
    ├── networking/              # private networking, egress controls for tools
    └── storage/                 # object storage for weights/data, model registry
```
**Production must-haves:** per-tenant isolation of conversations and files, data retention/deletion controls, abuse and safety layers in the request path, streaming with backpressure, idempotent billing, GPU cost observability, model rollout by canary + evals, incident and rollback for models.
