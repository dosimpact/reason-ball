# SEC retrieval gold

`retrieval-gold.json` contains 30 questions (15 Korean, 15 English) for the three
user-provided AAPL, CPNG, and NVDA 10-K reports. Each expected evidence phrase was
checked against the extracted Item text before running retrieval. The fixture
does not download or embed report bodies.

Run from `3-langgraph-fast` with `SEC_MODELING_KEY` configured:

```sh
uv run --env-file .env python scripts/validate_sec_retrieval.py --base-url http://127.0.0.1:2981
```

The runner specifies filing IDs but does not prefilter Items. An answer counts
as a hit only when retrieved evidence or an explicitly linked supporting Chunk
contains the expected phrase; finding that phrase somewhere in full Item HTML
does not count. `expectedItemCodes` documents the source locations and does not
make an irrelevant chunk count as a hit.

Acceptance requires Recall@10 ≥ 90%, zero cross-filing evidence, and 100%
successful evidence resolution. Korean and English cases share 15 information
needs, so this small bilingual regression set is not a general RAG benchmark.
The report records actual results; having the fixture is not evidence of PASS.

## Five-filing modeling resource benchmark

The [resource measurements](industry-pilot-full-resource.json) retain published,
failed, and outstanding runs separately. The [MU Item 1 control](industry-pilot-topic-worker-comparison.json)
compares one- and four-worker classification on identical chunk inputs.

`industry-pilot-corpus.json` identifies the matched filing bodies. Export
each latest 10-K to a separate `<accession>.json` in a local scratch directory.
Each JSON contains `accessionNo`, `cik`, `ticker`, `name`, `formType`,
`filingDate`, `reportDate`, `sourceUrl`, `sourceHtml`, and its SHA-256
`checksum`. The benchmark verifies each checksum before execution.

Start a disposable Neo4j 5.26 instance with a name beginning
`sec-lexical-baseline-` and an automatically allocated Bolt port bound to
`127.0.0.1`. Use an isolated database and confirm it is responsive before
starting the runner. Set `NEO4J_PASSWORD` for that instance, the local OAuth
proxy `SEC_EXTRACTION_BASE_URL` and its `SEC_EXTRACTION_API_KEY` if needed.
Pull `embeddinggemma-2:270m-nvfp4-text` into local Ollama. The runner uses
`SEC_OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`) and records zero
direct embedding cost. Use the same absolute usage directory for
concurrently running experiments.

From `3-langgraph-fast`, run:

```bash
uv run python scripts/benchmark_sec_full_modeling.py \
  --container sec-lexical-baseline-full \
  --source /absolute/scratch/source \
  --usage /absolute/scratch/shared-usage \
  --output /absolute/scratch/full-modeling.json \
  --accession 0000002488-26-000018 0000804328-26-000128 \
    0000723125-26-000023 0000707549-26-000037 0000883241-25-000028
```

The runner defaults to Modeling 1, then 3, then 2. Use `--stage 1 2` when
measuring Modeling 2 in its own instance, and specify `--attempts 2` when
measuring a bounded warm retry after a failure. `--topic-workers 4` opts into
parallel OAuth topic scoring across independent chunks inside an Item. The
runner records the worker count, and the default is one worker. If validation and bounded
repair cannot align the extracted entity/Fact graph with the chunk's original
propositions, the default benchmark profile retains those exact propositions
and their source links with no unverified entity/Fact edges. The output counts
affected statements and chunks. Use `--no-preserve-unresolved-statements` to
reproduce strict failure behavior. `--taxonomy-cache` seeds only
the disposable Arelle taxonomy cache and is optional. The runner writes an
atomic report after every filing, stores worker logs and caches beside the
report, and leaves the owned container available for inspection. Remove the
owned container and scratch directory after collecting the report.

Stage wall time runs from the normal modeling runtime entry point to its
terminal event. Worker peak RSS is per process. Docker memory is an absolute
sampled process-group footprint and includes the JVM heap and page cache.
Database and transaction disk figures are observed allocated-size changes and
can be zero inside preallocated files. Modeling 2 provider response durations
are sums across requests, with concurrent request intervals counted
individually. Per-Item elapsed time includes extraction, topic correction,
embedding, graph writes, and the Toolkit's own orchestration. Compare those
measurements separately from whole-stage time. Published-stage statistics use
successful publications, while individual results and provider-attempt summaries
also retain failures and retries.

The instrumented Modeling 2 worker measures six substages per filing.
Chunking measures the structural split and any coverage-counting pass used by
the measured worker revision.
Statement extraction and entity/Fact extraction use the pinned Toolkit
extractor entry points. Entity/Fact validation includes repairs; topic
scoring includes score validation, optional parallel responses and grouping.
Embedding/index measures graph construction and vector indexing. Final
validation/publication covers completeness and support checks, record writes
and the active generation change. A phase that did not start has a null
elapsed time. Overlapping intervals within a substage are unioned; framework
overhead outside the instrumented operations contributes only to total wall
time. The worker checkpoints span data beside its own report.

Provider calls are assigned to statement or entity/Fact extraction only when
the Chat Completions request has the corresponding fixed prompt prefix.
Unrecognized and pre-instrumentation requests retain the aggregate
extraction label. The report uses the shared ledger for request counts,
response time, and reported usage. Historical paid embedding reservations
remain visible when reading an older ledger. OAuth proxy usage is recorded as tokens. The
benchmark does not have an itemized USD rate for proxy generation.

## Local Gemma graph trial

The [paired protocol](gemma-graph-protocol.md) links the development and holdout
design to the [graded results](gemma-graph-paired-results.json) and
[verbatim evidence](gemma-graph-paired-evidence.json). A separate
[development rubric](gemma-graph-development.json) and
[holdout rubric](gemma-graph-holdout.json) preserve the frozen questions and
required sources. The answer generator receives the same evidence shape in
both arms. Reviewer labels and retrieval traces are written separately.

From `3-langgraph-fast`, use the same 16 checksum-verified filings described
above, a fresh loopback-only Neo4j container, native Ollama with
`embeddinggemma-2:270m-nvfp4-text`, and the local OAuth Responses proxy.
Set `NEO4J_URI` to the allocated disposable Bolt port and configure its
credentials. Point `SEC_OLLAMA_BASE_URL` at the local Ollama service. An
absolute `SEC_BENCHMARK_USAGE_DIR` shared by both arms caches each identical
live query vector for the pair.

```sh
PYTHONPATH=src uv run python scripts/evaluate_sec_gemma_graph.py build \
  --source /absolute/scratch/source
PYTHONPATH=src uv run python scripts/evaluate_sec_gemma_graph.py run \
  --source /absolute/scratch/source \
  --cases ../assets/sec-modeling/gemma-graph-holdout.json \
  --output /absolute/scratch/new-holdout-output
PYTHONPATH=src uv run python scripts/diagnose_sec_gemma_neighbors.py
```

Grade `blind.json` against the locked rubric before opening `reveal.json`.
The neighbor diagnostic only reads the development cases and performs no
LLM calls. Stop the owned Neo4j container after retrieval and any separate
Canvas checks finish.
