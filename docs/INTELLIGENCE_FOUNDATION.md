# Intelligence foundation

## Scope and boundary

`apps.intelligence` is an opt-in intelligence workflow. It persists a required
`IntelligenceAnalysis` foreign key to an Observation, exposes identifier-only
Celery start/resume tasks, and provides an assigned-Expert review surface. The
feature flag is `INTELLIGENCE_ENABLED=false` by default. A disabled service
returns a non-authoritative `disabled` contract result and does not construct an
OpenRouter provider, initialize a knowledge base, or access the network.

The v1 input contract intentionally accepts only a category, untrusted
description, and optional sample counts. It excludes account data, coordinates,
original images, private URLs, and observation-status fields. Outputs always
require human expert review and cannot mutate an Observation. Durable
approve/reject/revise actions update only analysis status; exactly one revision
is allowed.

## Reference assessment

The read-only `../EcoTrace-Intellegence` source contains the compatible
six-agent ordering: orchestrator, environmental research, classification,
evidence review, report, and vision. Its state separates runtime clients from
checkpoint data, bounds execution, labels retrieved material as untrusted, and
keeps final approval in a human review step. This foundation reuses that role
vocabulary, JSON-compatible state shape, bounded deterministic completeness
calculation, retrieval-request limits, explicit agent specifications, and a
bounded graph plan. The graph plan is deliberately not an executable LangGraph:
constructing it does not initialize clients, memory, or a checkpointer.

Its executable runtime depends on LangGraph/LangChain, ChromaDB, ONNX Runtime,
OpenAI-compatible client libraries, and their transitive native/runtime
dependencies. None are in EcoTrace's approved lock set, so they are deliberately
not imported, installed, or locked by this task. Generated Chroma indexes,
embedding weights, and source documents must stay outside Git. Configure an
absolute `INTELLIGENCE_KNOWLEDGE_BASE_PATH` only after a separately approved
knowledge-base ingest plan.

## Dependency and resource assessment

The foundation adds no third-party packages, persistent files, process, or
network use: its current incremental slug and idle-memory estimate is therefore
effectively zero beyond the small Python source files. The reference's
LangGraph/LangChain, ChromaDB and ONNX Runtime stack has not been verified
compatible with EcoTrace's locked Django 6.1/Python 3.13/Heroku runtime;
its native wheels, embedding-model assets and vector index make it a material
slug, RAM and boot-time risk for a Basic dyno. A future approval must pin a
tested dependency set and measure built slug size, idle/peak RSS, cold start,
and per-request token cost in a matching Linux build before enablement.

## T06-R01 runtime approval gate

### Exact reference comparison

Reference revision `73da2de49a3c746b36a15f00ee5d0f769e0083ae` pins:

| Component | Reference pin | EcoTrace lock | Finding |
| --- | --- | --- | --- |
| LangGraph | `langgraph==1.3.2` | absent | Python 3.13 supported; pure-Python wheel. |
| LangChain core | `langchain-core==1.9.2` | absent | required only if reference message/tool adapters are retained. |
| OpenRouter adapter | `langchain-openai==1.8.8`, `openai==3.66.0` | absent | optional: EcoTrace already has a direct lazy adapter. |
| Vector database | `chromadb==1.5.9` | absent | native `abi3` Linux wheel; reference also pulls Kubernetes, gRPC and telemetry. |
| Local embeddings | `onnxruntime==1.32.0`, `numpy==2.5.5` | absent | Linux CPython 3.13 wheel exists; local model files are a separate memory/slug cost. |
| Existing overlap | `requests==2.34.2`, `certifi==2026.11.20`, `typing-extensions==4.16.0` | same pins | no direct conflict identified. |

This is metadata compatibility only, not a resolved lock or runtime proof. PyPI
publishes a CPython 3.13 universal wheel for LangGraph 1.3.2, a Linux `abi3`
wheel for ChromaDB 1.5.9, and a CPython 3.13 manylinux wheel for ONNX Runtime
1.32.0. Heroku-24/Linux resolution must still be tested in an isolated image.

### Options and recommendation

| Option | Direct package proposal (not installed) | Retrieval | Conservative pre-benchmark estimate |
| --- | --- | --- | --- |
| Full reference | `langgraph==1.3.2`, `langchain-core==1.9.2`, `langchain-openai==1.8.8`, `openai==3.66.0`, `chromadb==1.5.9`, `onnxruntime==1.32.0`, `numpy==2.5.5`, `pypdf==7.3.1` | Chroma + local ONNX embeddings | **Reject pending evidence**: likely exceeds 400 MiB combined worker RSS once native runtime, model and index are loaded. |
| Lightweight (recommended) | `langgraph==1.3.2`, `langchain-core==1.9.2` | lazy, local, provenance-preserving lexical retrieval over a signed JSON corpus; no embedding model | **Candidate only**: target 220-320 MiB combined worker RSS; reject at 400 MiB. |

Both retain the six roles, deterministic completeness tool, bounded retrieval
with source/page/chunk citations, and explicit Human-in-the-Loop approval. The
orchestrator is deterministic; vision is disabled until a separate privacy and
media approval. The direct EcoTrace OpenRouter adapter avoids adding
`langchain-openai`/`openai` in the lightweight option. No package or lock change
is authorized by this document.

The estimates are planning ceilings, not measurements. The known full-runtime
Linux wheels alone include roughly 23 MiB for ChromaDB and 28 MiB for ONNX
Runtime before transitive packages, the embedding model, corpus/index, Django
and Celery. The lightweight proposal adds a roughly 0.3 MiB LangGraph wheel plus
its resolved pure-Python dependencies; its 220-320 MiB target reserves most of
the 400 MiB ceiling for the existing Django/Celery process and bounded corpus.

### Knowledge-base distribution

Build an immutable `epa-handbook-vN` artifact outside the dyno containing:
`manifest.json` (corpus version, source license, SHA-256, build timestamp),
bounded JSONL chunks (stable document/page/chunk identifiers), and a compact
lexical index. Verify the manifest and artifact hash before the first lazy read;
do not write indexes at boot. Include a reviewed small artifact in the slug only
if its measured size is accepted; otherwise fetch an immutable, authenticated
R2 object to `/tmp` per dyno, verify it, and fail closed. `/tmp` is cache only:
loss must not affect source integrity or application startup. Never distribute
unreviewed PDFs, generated Chroma indexes, model weights, or user observations.

### Enforceable execution and cost envelope

The future runtime must enforce these aggregate limits before every provider
call: maximum **4** model calls (research, classification, evidence review,
report), **2,000** aggregate input tokens, **1,000** aggregate output tokens,
**45 seconds** total execution, **0** provider retries, **8** tool calls, and
one human-requested report revision at most. A static approved rate card must
be configured with a ceiling of $1.00/M input and $4.00/M output tokens; reject
models with unknown or higher prices. This bounds estimated usage to **$0.006**
per analysis and the $5 initial budget to at most 833 attempted analyses before
a stricter owner-held aggregate budget counter stops requests. Actual provider
billing remains authoritative; this is a fail-closed admission calculation, not
a billing guarantee.

### Reproducible isolated benchmark

Run only after owner approval, from a clean clone with no production secrets or
observation data. It does not call OpenRouter; replace `requirements-ai.txt`
with exactly one proposed direct-package set above and use mocked agent/model
and corpus fixtures.

```powershell
docker build --pull --no-cache --platform linux/amd64 -f Dockerfile.ai-benchmark -t ecotrace-ai-benchmark .
docker image inspect ecotrace-ai-benchmark --format '{{.Size}}'
docker run --rm --memory=400m --memory-swap=400m --cpus=1 `
  -e OPENROUTER_API_KEY= -e INTELLIGENCE_ENABLED=false `
  ecotrace-ai-benchmark sh -lc '
    du -sh /usr/local/lib/python3.13/site-packages &&
    /usr/bin/time -f "rss_kib=%M elapsed_s=%e" python benchmark.py --mode idle &&
    /usr/bin/time -f "rss_kib=%M elapsed_s=%e" python benchmark.py --mode graph-mock &&
    /usr/bin/time -f "rss_kib=%M elapsed_s=%e" python benchmark.py --mode retrieval --runs 100'
```

`Dockerfile.ai-benchmark` must use `heroku/heroku:24` (or the documented
Heroku-24-compatible Python 3.13 base), install with
`pip install --only-binary=:all: -r requirements.txt -r requirements-ai.txt`,
copy only synthetic fixtures, and expose no port. `benchmark.py` must report
dependency bytes, startup-to-ready time, idle RSS after imports, peak RSS for a
mocked six-role graph, and p50/p95 retrieval latency. Acceptance threshold:
peak combined Django/Celery-worker process RSS must remain below **400 MiB**
with a 20% margin; otherwise reject the option. Independently record resolver
output using `pip install --dry-run --only-binary=:all:` in that container.

### Privacy gate

Free-text descriptions can contain names, contact information, addresses and
precise coordinates despite the v1 contract excluding dedicated fields. The
local `apps.intelligence.privacy` gate runs immediately before an OpenRouter
request. It deterministically redacts coordinate, email-like, phone-like and
HTTP/HTTPS URL values. Labeled identifier-like values and direct street-address
patterns are blocked: no provider request is made and the caller receives only
the non-disclosing `privacy_expert_review_required` category. Pattern matching
does not guarantee anonymity; the initial executable runtime should use
synthetic or explicitly curated text only until a privacy review accepts
residual re-identification risk.

## OpenRouter configuration

Use a dedicated `OPENROUTER_API_KEY` only in the eventual protected deployment
environment; never place it in settings or source. The adapter is lazy, uses the
fixed HTTPS OpenRouter completions endpoint, one request, no retries, a maximum
30-second timeout, 512 output tokens, and a 4,000-character prompt bound. It
maps provider failures to a safe category without retaining response bodies.
It is not wired to observations in this foundation and must not receive raw
images, precise coordinates, personal data, or private-media URLs.

The current defaults are: 10 seconds, 400 tokens, 12 graph steps, and 8 tool
calls. The initial budget is $5: model selection, per-call budget accounting,
and any production enablement require owner approval in a later task. There are
no live requests in this task.

## Next approval gate

Before persistence or Celery integration, approve and lock compatible packages
for the deployed Python/Heroku stack; measure slug/RAM/boot impact of ChromaDB,
ONNX Runtime and their native dependencies; establish an allowlisted EPA corpus
with provenance; and define expert UI, audit logging, consent/privacy review,
per-request cost caps, and cancellation behavior. LangGraph checkpointer/HITL
memory must remain separate from Django session and observation data.

## T06-R02 executable benchmark runtime

`apps.intelligence.runtime` now lazily constructs the approved LangGraph only
when the benchmark explicitly calls it. It executes orchestrator, research,
classification, evidence review, vision and report roles in order; vision is a
recorded privacy-pending skip. Lexical retrieval works solely over the synthetic
allowlisted corpus and returns stable source/document/page citations. The graph
uses LangGraph `interrupt` plus `MemorySaver` for an isolated approval resume;
approval is the only successful resume outcome. A requested revision fails
closed because the four-call aggregate cap is already consumed.

The mutable benchmark budget enforces the 45-second deadline, four calls,
2,000 estimated input tokens, 1,000 estimated output tokens and eight tools;
the mock provider has no retries, tracing or telemetry. The runtime is not
registered in Django startup and remains unavailable unless its benchmark-only
dependencies are installed.

Run the following from PowerShell after Docker Desktop is available:

```powershell
.\benchmark\run-ai-benchmark.ps1
```

The script creates a fresh temporary allowlisted context containing only
`requirements.txt`, application/settings source, and `benchmark`; it never copies
`.env`, `.local`, Git metadata, production data or credentials. It reports
container/image information and a JSON measurement including process peak RSS,
cold graph execution, interrupt/resume, retrieval p50/p95, provider-call count,
approval status and calculated cost. Measure total container memory separately
while it runs with `docker stats`; accept only <320 MiB peak and reject at or
above 400 MiB. The benchmark is synthetic and makes no OpenRouter request.

## T06-R03 state and allocation correction

The benchmark failure was caused by `StateGraph(dict)`: it declared no explicit
channels, so the orchestrator update did not preserve the incoming
`request_text` for environmental research. `RuntimeState` now declares
`request_text` as required and every state field used across transitions. No
node substitutes a fallback for a missing request; direct indexing deliberately
fails malformed invocations. Checkpoint/resume retains the required input.

Provider allocation is now three initial calls (research, classification,
report); evidence review is deterministic, vision is a privacy-pending skip,
and the fourth call is reserved for exactly one requested report revision.
The same mutable execution budget spans checkpoint/resume. The isolated runner
executes `benchmark/runtime_checks.py` before the timed benchmark and stops on
any failure. It holds the constrained container briefly while `docker stats`
captures total container memory rather than only process RSS.

## T06-R04 checkpoint serialization and memory telemetry

Checkpoint state now stores evidence as JSON-compatible dictionaries containing
only `source`, `excerpt`, `document_id`, and `page`; contract objects remain at
the retrieval boundary and are never serialized by LangGraph. Benchmark checks
and timed execution set `LANGGRAPH_STRICT_MSGPACK=true`, exercising approval
and revision resume without unregistered-object serialization warnings. The
timed JSON output includes cgroup-v2 `memory.current` and `memory.peak` when
available. Keep the 320 MiB target and reject any observed cgroup peak at or
above the 400 MiB cgroup limit.

## T06-R05 production-shaped offline worker benchmark

The isolated benchmark now loads Django test settings and Celery task discovery
with the production worker shape retained for measurement (`ecotrace` queue,
concurrency one), but never connects a broker. It builds a baseline image from
the existing lock and a second image with only the approved benchmark packages,
then prints the incremental image bytes. Baseline and AI modes report cgroup
memory; AI mode runs 20 independent synthetic analyses, alternates approval and
one revision, asserts three/four calls respectively, and emits per-analysis
calls to demonstrate budget isolation. Keep the 320 MiB target and reject any
cgroup peak at or above 400 MiB. Do not add LangGraph packages to production
locks unless the owner accepts the measured baseline/AI delta and peak results.

## T06-R06 real isolated worker gate

The benchmark now includes an internal Docker network with disposable Redis DB
15 and a benchmark-only Celery application. Its worker command matches the
Procfile queue, hostname shape and concurrency, adding explicit `prefork` pool
selection. Twenty JSON-only synthetic tasks execute mocked analyses, alternate
approval/revision, and assert independent 3/4-call budgets. Redis is not
published and the internal network has no route to production services.

`benchmark/requirements-ai-candidate.txt` is the reproducible direct-pin
candidate (`langgraph==1.3.2`, `langchain-core==1.9.2`); generate and review a
complete transitive lock only inside this disposable image before any production
lock proposal. Owner benchmark evidence currently supports the resource gate:
baseline cgroup peak 62.50 MiB, AI peak 99.31 MiB, image increment 95,682,828
bytes, and 20/20 isolated analyses passed. Both peaks are below 320 MiB; 400
MiB remains the hard rejection ceiling.

The real-worker client is invoked as `python -m benchmark.worker_client` from
`/workspace`; `benchmark/__init__.py` prevents module shadowing. Before Compose
cleanup, the runner reads the worker's cgroup-v2 `memory.peak` through `docker
exec`. Terminating PowerShell errors still propagate after the `finally` block
removes only the isolated Redis volumes and internal network.

## Day 17 owner-verified completion record

The AI research/prototype phase is complete. Owner-verified isolated evidence:
strict LangGraph checks passed; the standalone benchmark cgroup peak was 99.12
MiB; the real Celery/Redis worker completed 20/20 synthetic analyses with
independent budgets; worker cgroup peak was 119,115,776 bytes (113.60 MiB);
incremental benchmark image size was 95,683,743 bytes; and Docker cleanup
passed. These results are below the 320 MiB target and 400 MiB hard ceiling.

This record does not authorize production integration. Pending work remains:
review and lock the complete production dependency graph, approve/version a
real provenance-controlled corpus, complete privacy/UI/persistence work, and
perform explicitly authorized live OpenRouter validation. Intelligence remains
disabled by default and all verified AI evidence uses mocked providers and
synthetic data.

## Day 18 integrated lifecycle

The implemented path is Observation → assigned Expert start → identifier-only
Celery task → local privacy screen → bounded six-role graph → durable
`IntelligenceAnalysis` → assigned Expert approve/reject/revise. LangGraph
checkpoints are not persisted: workflow reconstruction uses the durable UUID and
analysis row. The repository permits only safe report, citation, trace, usage,
limitation, resume-state, and diagnostic fields; raw descriptions, coordinates,
contact data, private URLs, provider payloads, secrets, and exception bodies are
not stored or rendered. The Expert page bounds citations and agent trace output.

OpenRouter configuration is environment-only. Provider construction is lazy and
requires enabled mode, a model, and a key; provider/limit failures become fixed
diagnostic codes. `smoke_openrouter_intelligence --observation-id <id>` can make
one live request only when both `INTELLIGENCE_ENABLED=true` and
`INTELLIGENCE_LIVE_SMOKE_ENABLED=true` are explicitly set. No live request is
part of normal startup, tests, Celery dispatch, or this record.
