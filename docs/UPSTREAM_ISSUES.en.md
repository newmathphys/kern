# Ready-to-send upstream reports (drafts)

Two defects found by KERN in real code. The texts below are ready to be sent from a browser.
**Before sending:** open the file on GitHub once and re-check the line numbers — they are given for
specific slices (the SHAs are pinned below).

> Russian version: [`UPSTREAM_ISSUES.md`](UPSTREAM_ISSUES.md).

---

## 1. TigerBeetle: `assert len(...)` after indexing

* **Where:** `https://github.com/tigerbeetle/tigerbeetle/issues`
* **File:** `src/clients/python/tests/test_conformance.py`, lines **6169–6170** at slice `68958eb7`
* **Title:** `test_conformance.py: length guard placed after indexing transfers_1[0]`

```markdown
In `test_conformance.py` (around lines 6169-6170 in `68958eb7`), `transfers_1[0]` is indexed one
line before the length assertion:

    transfer = transfers_1[0]
    assert len(transfers_1) == 1

If `transfers_1` is empty, the index access raises an unhandled
`IndexError: list index out of range` **before** the assertion that would have explained it.

Suggested fix — swap the two lines so the guard precedes the access:

    assert len(transfers_1) == 1
    transfer = transfers_1[0]

(Found with static bounds analysis in KERN — https://github.com/newmathphys/kern)
```

**CHECKED AGAINST THE FILE (2026-11-09):** the file was downloaded straight from
`raw.githubusercontent.com` at slice `68958eb7` (13 574 lines) and lines 6167-6172 were printed:

    6169  transfer_lookup_1 = transfers_1[0]      <- indexing
    6170  assert len(transfers_1) == 1            <- the guard AFTER it

So the line number and the order of statements are confirmed on the real file — it can be sent.

---

## 2. xxHash: `updateBit` — WITHDRAWN FROM SENDING (same class as #50)

**Do not send.** `updateBit` is also a `static` helper, and `level` inside `tests/collisions/main.c`
is always non-negative. This is a LATENT case, not a report (see `docs/upstream/SENT.md`: the rule
"no live bug — no report", and the dialogue with the maintainer of `tidwall/hashmap.c` #50). The class
was closed mechanically: rule B (`#617`) suppresses such findings, and the label
`[LATENT / CALLER-CONST]` comes from `#616`.

## 3. An independent receipt (one minute of anyone's time)

```bash
git clone --depth 1 https://github.com/newmathphys/kern.git && cd kern
bash tools/double_lock_demo.sh     # expect: [OK] ДВОЙНОЙ ЗАМОК СРАБОТАЛ
bash tools/pilot_receipt.sh        # expect: PILOT RECEIPT: PASS (8/8)
```

If the output matches, that closes item **T7** (independent acceptance): the proof was produced
neither on the author's machine nor by a binary the author built locally.

## SENT 2026-11-09

* `tidwall/hashmap.c` — https://github.com/tidwall/hashmap.c/issues/50
* `TheAlgorithms/C` — https://github.com/TheAlgorithms/C/issues/1598

Receipts: `docs/upstream/SENT.md`. Status — waiting for the maintainers' reply.
