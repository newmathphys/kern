# KERN v2.8.29

> Русская версия: [`RELEASE_NOTES_v2.8.29.ru.md`](RELEASE_NOTES_v2.8.29.ru.md).

One defect, and it was found by KERN on KERN.

## A slice was accused as an index

`--xray` pointed at our own `tools/live_replay.py` produced, in the helper `_short`:

```
[BOUNDS PATH] _short: `txt[limit]` (строка 525) — возможен выход за границы
counterexample: limit = -1, kern_len_txt = 0
```

The code is `txt[:limit]` — a **slice**, not an index. The slice branch took the slice's
**upper bound** and fed it into the **index** obligation `0 <= b < len(arr)`. In Python a slice never
raises: `txt[:-1]`, `txt[:999]`, `txt[-5:]` are legal at any length, including the empty string. So
the accusation was false **by construction**, not merely improbable — the same class as an earlier
`Path / str` read as division and as guards the analyzer did not model.

A slice now yields only an honest note:

```
note: [BOUNDS SLICE] _short: `txt[срез]` — срез не обвиняется: Python обрезает сам
(отрицательная и превышающая длину границы легальны), шаг и нижняя граница НЕ моделируются
— это НЕОПРЕДЕЛЁННОСТЬ (N), не находка
```

Index checks still accuse exactly as before. Measured: `--xray tools/live_replay.py` findings **1 → 0**.

## How it is held (two-sided, so the fix cannot be a silencing)

`make xray-check` contains regression `#652` against `tests/fixtures/xray_slice_bounds.py`:

- `slice_head(data, limit): return data[:limit]` — must **not** be a finding (note only);
- `index_at(data, i): return data[i]` — must **still** be a finding.

If the second one stops being reported, the gate goes red: a detector that stops accusing is not a
fixed detector, it is a silenced one.

## Verify it yourself

```bash
printf 'def f(txt, limit=90):\n    return txt if len(txt) <= limit else txt[:limit] + "..."\n' > /tmp/s.py
kernc --xray /tmp/s.py        # находок 0 + заметка [BOUNDS SLICE]
```

The published archive is checked every night by `tools/release_canary.sh` (SHA-256, `--doctor`, the
Go SKIP, delta codes `0 / 1 / 2`) — the promise this release is about is now on that list too.
