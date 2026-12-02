# KERN v2.8.27

> Русская версия: [`RELEASE_NOTES_v2.8.27.ru.md`](RELEASE_NOTES_v2.8.27.ru.md).

Two product-surface defects found by using the *published* `v2.8.26` archive the way a stranger
would: download, verify SHA-256, `--doctor`, then point the GitHub Action at real code.

## 1. Go no longer stays silent

`--xray` on a Go file with a blatant out-of-bounds (`func pick(xs [3]int) int { return xs[5] }`)
and an `int32` overflow used to report `функций проверено 0 / 2, находок 0` with **rc=0** — silence
that reads as "clean". A user could add the Action to a Go repository and get a permanently green
gate. Go files are still parsed but yield no obligations; that is now **named**:

```
[SKIP] go: 1 файл(ов) разобраны, но обязательств 0 — это НЕ "чисто", это "НЕ ПРОВЕРЕНО"
```

The published promise was lowered accordingly (`llms.txt`, MCP manifests): X-ray covers Python,
Zig, C, Rust and TS/JS; Go is parsed but reports an explicit SKIP. Regression pinned in
`make xray-check`.

## 2. `--delta` no longer red by default

In the packaged appliance the behavioural layer is unavailable, so `tool_errors` was never empty,
and `--delta` returned **rc=2 on every changed `.py`** — even when the change introduced zero
findings. For the Action that meant "red on any Python PR": formally honest, practically unusable.

Exit codes now answer the gate's actual question:

| Situation | Code |
|---|---|
| this change introduced new findings | `1` (blocks) |
| no new findings, behavioural layer unavailable | `0` + named skip in stderr, `semantic_incomplete: true` in JSON |
| `--block-on-diverged` requested and the layer is unavailable | `2` (they asked for it) |
| invalid path / incomplete appliance | `2` |

Measured on the archive-like flow: clean edit `0`, new finding `1`, same tree `0`, bad path `2`,
`--block-on-diverged` `2`.

## What did not change

Core, proofs and the night contour are untouched: `kernc`, the proof checker, Belnap B4 and the
147 Lean theorems are the same as in `v2.8.26`.
