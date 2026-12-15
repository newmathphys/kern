# THREAT MODEL

> **Scope:** KERN v2.5.x — the contract-verification core, the C-ABI, KERNFS/KIMG, release
> attestation, the showcase. The document answers "what exactly does KERN protect against, and where
> does the protection end", not "we are secure".

> Russian original: [`THREAT_MODEL.md`](THREAT_MODEL.md).

## 1. Assets

| Asset | Why it matters | Where it lives |
|:--|:--|:--|
| The verdict (`T`/`F`/`N`/`B`) | the decision "let the code through" | `src/next/truth.zig`, `src/verifier/*` |
| The `.proof` certificate | a proof without trusting the checker | `admission_gate.zig`, `proof_check.zig` |
| The release attestation | the link "binary ↔ commit ↔ build command" | `kern.intoto.jsonl`, `.sig` |
| The owner key | signing attestations and `.kimg` | `~/.kern_owner_private.pem` (outside the repository) |
| `@kern:` contracts | the specification that must not be weakened | `docs/contracts.lock.json` |
| `.kimg` / KERNFS images | data integrity on disk | `src/core/*` |
| The showcase and its numbers | the reader's trust | `README*`, `docs/index.html`, `docs/facts.json` |

## 2. Adversaries and what they can do

| Adversary | Capabilities | What stops it | Residual risk |
|:--|:--|:--|:--|
| **An AI agent with write access** | edits code, contracts, documentation; "fixes" tests | can-fail harness, `contracts-lock`, `metrics-guard`, `sync-check`, `ai-traces-check`, `secrets-check` | the agent can weaken `@kern:ensures` if a human accepted the diff without looking; the lock catches it **after** the commit |
| **Untrusted input** (a `.kimg` file, SMT-LIB, source under check) | `offset+size` overflow, a giant `object_count`, `../`/NUL in paths, ReDoS patterns | checked arithmetic, limits, `validatePath`, timeouts, `redos.zig` | new formats/fields may bypass the limits — every extension needs a golden vector |
| **Artefact substitution** | swap the binary/attestation/signature | `SHA256SUMS`, Ed25519, `kid`, `attests_commit`, `tree_sha256` | the signature is **ours**, not a third-party builder: compromising the owner key is indistinguishable from a legitimate release |
| **A compromised key** | issue a "legitimate" attestation | `kid` + a published fingerprint + a revocation list (`INCIDENT_RESPONSE.md`) | there is no transparency log (Rekor) → a revocation is not visible automatically |
| **A compromised repository/CI** | change `tools/*`, bypass the gates | the gates live in the repository → they can be changed by the same commit | **not solvable without an external trusted builder** |
| **The author of the showcase (human/agent)** | write "it works" when it does not | `metrics-guard`, `sync-check`, `citations-check`, `codecheck`, `conformance-check` | semantic statements without a number are checked by review only |
| **A network attacker against the site** | XSS through data, JSON substitution | a static site, data from the repository, no backend | third-party links/fonts are outside our control |

## 3. Trust boundaries

```
[source] --(contracts)--> [kernc] --(SMT)--> [Z3] --(verdict)--> [gates]
                                                  ^
                                    Z3 is a TRUSTED component:
                                    unsat counts as proved
[git] --(tree_sha256)--> [make seal] --(Ed25519)--> [kernc.intoto.jsonl]
                                                  ^
                                    the owner key is TRUSTED
```

| Inside the TCB | Outside the TCB |
|:--|:--|
| Z3 (its `unsat`) | the proof checker (it verifies certificates itself, `trusted: 0`) |
| the owner key | a user who does not verify the signature |
| git history (it cannot be rewritten without a force-push) | GitHub as hosting |

**`trusted: 0` refers to the proof checker, NOT to the whole system.** Z3 is trusted; that can only
be removed by proof production (backlog).

## 4. What KERN does NOT protect

- It does **not** prove the absence of bugs in someone else's code: a contract can be incomplete.
- It does **not** detect a malicious contract (`requires = false` ⇒ "proved" vacuously).
- It does **not** protect against the compromise of the owner's GitHub account.
- It does **not** provide execution isolation: `kernx` is a VM with no host calls, but it is not an OS
  sandbox.
- It does **not** guarantee byte-identical builds: a local and a CI build may differ in toolchain
  paths (see `ATTESTATION_PASSPORT.md`).

## 5. The checks that back the model

`make ci` · `make canfail` (the full contour: every check is proved "able to fail") ·
`make secrets-check` · `make verify-attestation` · `make metrics-guard` · `make sync-check` ·
`make citations-check` · `make conformance-check` · `make codecheck` (FP = 0).

Every new CHECK target must be able to fail — otherwise it is not a protection but a decoration.
