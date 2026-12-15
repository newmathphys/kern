# External trust bundle: six things, in this order

For someone evaluating KERN without reading the source. Each item is short, and each points at
evidence that is produced by a command, not by prose.

| # | Question you have | Read / run | What you get |
|--:|---|---|---|
| 1 | Can I run it at all? | [`FIRST_RUN.md`](FIRST_RUN.md) — three commands | the release appliance on **your** folder, six-line report |
| 2 | What does it actually claim? | [`CONTRACT.md`](CONTRACT.md) — generated | verdicts counted in code, 5 named trust boundaries, counters from `facts.json` |
| 3 | Why should I believe the claims? | [`PROOF.md`](PROOF.md) — one page | three checkable assertions + how to reproduce in 10 s / 1 min / 5 min / 10 min |
| 4 | Will it hold on **my** machine? | [`COMPATIBILITY.md`](COMPATIBILITY.md) + [`COMPATIBILITY_POLICY.md`](COMPATIBILITY_POLICY.md) | versions measured here, supported ranges, what fails the gate |
| 5 | How does it fail? | [`PROOF.md`](PROOF.md) §4 and one live run | a named `SKIP`, `audit_delta` returning `rc=2`, a tripwire gate refusing |
| 6 | How do I gate my pull requests? | [`ACTION_PR_DELTA.md`](ACTION_PR_DELTA.md) | `uses: newmathphys/kern-action@v1`, SARIF annotations in the review |

## A typical report (measured, `DaveGamble/cJSON` @ `6d9f244`)

```
рентген   : функций 65 | проверено 24 | тривиальных 10 | пропущено 31 | находок 0
ПОЧЕМУ ПРОПУЩЕНО (топ-3):
  - логическое отрицание `!` в форме, которую не переводим × 6
  - синтаксис Python после перевода C-like × 5
  - индекс массива не литерал окна — гард не переводим (#570) × 3
```

Zero findings and 31 **named** skips on a foreign repository is the normal honest outcome.

## A typical refusal (measured, `hero_path` stage 4)

```
[PASS] 4. блокировка merge (delta rc) — регресс rc=2, неизменное rc=0
```

A change that introduces a finding is blocked; a change that does not is allowed. Reproduce it
with `python3 tools/hero_path.py` (four stages, under a minute).

## What is deliberately not here

No feature list, no benchmark against other tools, no claims about "all bugs". The boundaries
are the product: `SKIP` with a reason is a first-class answer, and the third answer — "I do not
know" — is never replaced by the first.
