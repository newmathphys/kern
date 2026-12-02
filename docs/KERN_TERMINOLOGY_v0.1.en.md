# KERN Terminology Standard v0.1

> ⚠️ **HISTORICAL (v0.1).** The normative terminology of an early stage. The sentence
> "the compiler is not implemented yet" refers to that time; KERN is implemented (v2.5.1).
> The document is kept as the history of the terminology.

> Russian original: [`KERN_TERMINOLOGY_v0.1.md`](KERN_TERMINOLOGY_v0.1.md).

**Status:** a draft normative terminology for the designed KERN / `kernc` / `.kbin`.
**Important:** this is a specification of terms, not a claim that the KERN compiler is already
implemented.

## 1. The single-terminology rule

One term must denote one entity. Different concepts must not share one status. The language, the
machine schema, the CLI, the logs and the reports use the same canonical names.

- Canonical names of entities and fields are English `snake_case`.
- Human documentation is in the author's language, with the canonical term in brackets on first use.
- Object identifiers are stable and must not depend on the display name alone.
- Synonyms are allowed only at the user-interface level; in the machine core they are normalised to
  the canonical term.
- An unknown value, a negative result and an execution error are different states.

## 2. Domain-model objects (ontology)

| Canonical term | Meaning |
|---|---|
| `workspace` | The directory/set of repositories inside which the study happens. |
| `project` | A logically identifiable system studied as a whole. |
| `corpus` | The full set of sources included in a particular analysis run. |
| `artifact` | Any discovered object: a file, a database, a binary, a log, a dataset or a URL source. |
| `artifact_revision` | An artifact in a concrete state, described by a hash/version/snapshot. |
| `source_location` | A path, a line/byte range, a JSON Pointer, a notebook cell or any other address inside a source. |
| `symbol` | A function, class, method, type, variable, constant, theorem or any other named element. |
| `module` | A logical/technical unit of code or a subsystem. |
| `claim` | An atomic, checkable statement about the project. |
| `evidence` | Primary or derived material used to evaluate a claim. Evidence itself is not the truth of the claim. |
| `observation` | A directly recorded result of reading, measuring or a tool. |
| `verification` | A described procedure comparing a claim against required criteria. |
| `verdict` | The outcome of checking a claim under a specific rule. |
| `execution` | A concrete run of a command, a test, a build, a proof checker or an experiment. |
| `experiment` | A controlled procedure with a question/hypothesis, conditions, inputs and a result. |
| `proof` | A formal proof or a reference to a proof artifact checked by the named trusted kernel. |
| `metric` | A numeric/categorical measurement with a definition, a unit and a method. |
| `relation` | A typed directed link between two entities. |
| `provenance` | A record of where an object/claim came from and which transformations produced it. |
| `decision_record` | The question, known facts, options, criteria, the choice, reasons, consequences and review conditions. |
| `issue` | A discovered defect, risk or mismatch. |
| `blocker` | A condition that prevents finishing a specific task/check. |
| `open_question` | A substantial question not resolved by the current evidence. |
| `snapshot` | An immutable logical state of the corpus and the index at a point in time. |
| `delta` | The set of additions, deletions and changes between two snapshots. |
| `agent_task` | A bounded task with inputs, permissions and acceptance criteria. |
| `agent_packet` | A compact machine-readable context with which one agent hands work to another. |
| `capability` | A confirmed or claimed ability of a tool/model, with its own verification status. |
| `tool` | An external program/API/checking mechanism that the system can call. |
| `trace` | An ordered record of related events/calls for reconstructing an execution. |
| `cache_entry` | A computation result bound to input fingerprints, the method version and provenance. |
| `diagnostic` | A machine record of an error, a warning, a skip or a limitation. |

## 3. Key distinctions that must not be mixed

1. `claim` — what is asserted; `evidence` — what it is supported with; `verdict` — what the given
   verification procedure decided.
2. `observation` — what the tool directly reported; the interpretation of an observation is stored
   separately.
3. `execution` — the record of a run; `execution_result` — its output and status; the presence of
   source code does not prove a run.
4. `proof` — a formal proof; `test` — a finite check; `benchmark` — a measurement; they are not
   interchangeable.
5. `verified` does not mean `proven` in every sense: `verification_method` and the scope of the claim
   are always kept.
6. `unknown` does not mean `false`; `not_found` means only "not found in this corpus/procedure".
7. `error` — a mechanism failure; `failed` — the checked operation finished unsuccessfully;
   `blocked` — the operation could not be performed.
8. `semantic_similarity` — similarity; `same_meaning` — a stronger hypothesis and is not established
   without a separate check.
9. `model_assertion` — a model's output; it is not independent evidence by itself.
10. `snapshot` — a fixed state; `cache` — a derived accelerator and not a source of truth.


## 4. Verdicts and states

### 4.1 Claim verdict (`claim_verdict`)

- `supported` — the support criteria hold within the stated scope.
- `refuted` — the applied procedure obtained sufficient refutation.
- `unresolved` — not enough data/checking.
- `conflicted` — there is incompatible evidence and the conflict is not resolved.
- `out_of_scope` — the claim does not belong to the current corpus or verification policy.

### 4.2 Verification status (`verification_status`)

`planned` · `running` · `passed` · `failed` · `blocked` · `cancelled` · `not_run`

### 4.3 Artifact/index state (`artifact_state`)

`discovered` · `readable` · `parsed` · `indexed` · `unsupported` · `unreadable` · `excluded` ·
`stale` · `missing`

### 4.4 `e=1`

`e=1` is a binary admission flag for a specific claim after it passes its mandatory criteria. It is
computed by the system under a typed policy, and is not assigned by KERN's author or by a language
model. For an unverified or conflicted claim, `e=0`. The flag does not mean universal philosophical
truth; it holds within the declared corpus, method and premises.

## 5. Pipeline stages (`pipeline_stage`)

The canonical pipeline:

1. `discover` — find the roots and sources.
2. `scope` — fix the boundaries of the study and the exclusions.
3. `inventory` — enumerate the artifacts.
4. `fingerprint` — compute the fingerprints of the sources.
5. `extract` — extract the original content with a suitable adapter.
6. `parse` — parse the format into a structure.
7. `normalize` — bring the structure to a canonical representation without losing the source.
8. `resolve` — resolve identifiers and references.
9. `link` — build typed links.
10. `index` — create search indexes.
11. `verify` — run the assigned checks.
12. `snapshot` — fix the state.
13. `diff` — compare two states.
14. `query` — perform a search/graph walk.
15. `export` — produce reports and serialisations.
16. `handoff` — hand the task to another agent.
17. `replay` — repeat an execution from saved inputs.

`compile` is reserved for transforming source `.kern` into the canonical intermediate model and
checking its semantics; `build` is the orchestration of the required stages.

## 6. Cache and reproducibility

| Term | Definition |
|---|---|
| `input_fingerprint` | A fingerprint of all significant inputs of an operation, including source hashes and parameters. |
| `cache_key` | A deterministic key from the input fingerprint, the version of the algorithm/model/schema and the mode. |
| `cache_hit` | A record found with a fully matching key and valid dependencies. |
| `cache_miss` | No valid record exists for the key. |
| `cache_invalidation` | The record is deemed unusable because of changed inputs/version/dependencies. |
| `replay` | A repetition of an operation from recorded inputs and parameters. |
| `reproducible` | The repetition reached a comparable result under predefined rules. |
| `stale` | The derived result refers to an outdated input or method. |

The cache must not be a source of truth. A key for an AI answer must include at least the
model/version, the mode, the instruction template, the context hashes, the output schema and the tools
used. If the model does not report a version or parameters, that is marked as unknown.

## 7. AI-call terms

- `model_profile` — discovered metadata of the model.
- `model_assertion` — a statement produced by the model.
- `model_request` — the input request to the model.
- `model_response` — the model's answer.
- `tool_call` — a structured request to call a tool.
- `tool_result` — the tool's actual answer.
- `agent_trace` — the link between request, tool call, tool result, response and affected artifacts.
- `context_bundle` — the minimally sufficient selection of fragments and sources for one task.
- `token_usage` — token consumption measured or declared by the platform, with the measurement
  source named.

## 8. Naming

- Types/enums: `PascalCase` in Zig, e.g. `ClaimVerdict`.
- Functions/fields: `snake_case`, e.g. `verify_claim`.
- CLI commands: lower-case verbs (`scan`, `build`, `verify`, `diff`, `trace`, `packet`).
- Typed identifiers: `claim:...`, `artifact:...`, `run:...`, `proof:...`.
- Files: source `.kern`, binary snapshot `.kbin`, SQLite catalogue `.kdb`, portable package `.kpack`
  (a provisional name until the specification is frozen).
- Never reuse the ID of a deleted object for another object.

## 9. Mandatory provenance fields

Any derived record must contain, where applicable:

`id` · `kind` · `source_refs[]` · `source_hashes[]` · `method_id` · `method_version` · `run_id` ·
`created_at` · `status` · `limitations[]`

A missing field is not filled with an invented value; it gets `null`/`unknown` according to the
schema.

## 10. Policy for changing the terminology

- The v0.1 terms are canonical for the first implementations.
- Changing a definition requires a version bump of the dictionary.
- Renaming a field is done as a schema migration; old names may be kept as input aliases but must not
  reach the canonical export.
- A parser must report unknown terms rather than silently reinterpreting them.
- The machine-readable dictionary must live next to the specification and take part in compiler tests.

