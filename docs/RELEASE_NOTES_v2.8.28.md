# KERN v2.8.28

> Русская версия: [`RELEASE_NOTES_v2.8.28.ru.md`](RELEASE_NOTES_v2.8.28.ru.md).

One defect, found by putting the gate into a real pull request for the first time.

## `base: origin/main` from our own documentation did not work

The base step ran

```bash
git fetch --no-tags --depth=1 origin "origin/main"
fatal: couldn't find remote ref origin/main      -> exit 128
```

`origin/main` is a LOCAL ref while `git fetch` expects a ref on the remote, so a user who copied
the documented example got a red X without any finding behind it. The input is now normalised:
`main`, `refs/heads/main` and `origin/main` all work, and a commit SHA is accepted as a last resort;
if nothing can be fetched the step fails with `::error` and rc=2 naming what to pass instead.

## How it was verified (outside the repository, as a user)

A public demo repository was created — `newmathphys/kern-gate-demo` — with two pull requests:

| PR | Content | Gate |
|---|---|---|
| #1 | harmless change (comment + a pure helper) | **pass**, 9 s |
| #2 | adds an unguarded division | **fail**, 8 s, `KERN: это изменение ВНЕСЛО новое обвинение`, `CRASH PATH` in the report |

The log now shows the normalisation working: `[i] база: main -> refs/heads/main (файлов: 3)`.

## What did not change

Core, proofs, Belnap B4 and the night contour are unchanged from `v2.8.27`.
