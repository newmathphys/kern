# KERN v2.8.30

> Русская версия: [`RELEASE_NOTES_v2.8.30.ru.md`](RELEASE_NOTES_v2.8.30.ru.md).

Three defects, all of the same shape: **a document or a detector said something it did not do.**

## 1. The contract's "RU mirror" was a copy of the English file (#653)

`tools/gen_contract.py` accepted a `ru` parameter and never used it: `_render(d, ru=True)` returned
the same `_HEAD`. So `docs/CONTRACT.ru.md` was byte-identical to `CONTRACT.md` while the
documentation map called it an "RU mirror". Two real templates now exist (`_HEAD` / `_HEAD_RU`), and
`contract-check` catches drift.

Found by the new `tools/docs_lang_map.py`, which measures language **by content** (share of Cyrillic in
prose; code fences and receipt tables excluded) instead of by file name — the first manual census
judged by name and lied in both directions: "56 documents without RU" were really 14, while 45 exist
only in Russian.

## 2. The parity gate counted file names as prose (#654)

`docs-parity` (#506) announced "298 Cyrillic characters in prose" in `docs/README.en.md`, and not one
of them was prose: it counted **file names inside links**
(`[АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md](АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md)`). A path is an identifier — that file
cannot be renamed without breaking every link to it. Link targets are now stripped before counting,
the link text stays under the check, and identifier names go into backticks. Measured: 298 → 0, while
the #506 selftest still catches genuine Russian prose in an English document.

## 3. The `nan-sort` detector accused code that is guarded one level down (#657)

A hunt over three fresh targets — `GreptimeTeam/greptimedb` (`iqr.rs:153`), `pola-rs/polars`
(`cut.rs:138`), `qdrant/qdrant` (`p_square.rs:612`) — produced **0 findings and 3 guards**, in three
different places: `is_finite()` **inside** the helper `collect_window_values`, `polars_ensure!` one
line above, and a hit inside a test body at all. The detector reported the first one as a finding — a
false accusation **by construction**, the same class as the earlier `parry` / `rustybuzz` cases.

A sorted slice assigned from a **call** now yields a note (class N, reason named) instead of a
finding. Two-sided control: a slice coming from an **argument** of a public function must still be
accused — `plotters quartiles.rs:48` remains a finding, exactly as it should. Measured: three files →
0 findings; plotters → 1; selftest 13/13 with two new two-sided points.

## 4. Documentation: the whole release series is now bilingual

Every release note from v2.5.0 to v2.8.29, plus the trophy registry (25 cases A–Y), the documentation
map, the anatomy of a proof, the capability passport, the term dictionary, the threat model, key
management, incident response and the field audit now exist in both languages. The measurement is a
tool, not a promise:

```bash
python3 tools/docs_lang_map.py      # 191 documents · 90 bilingual pairs · 0 EN-only work
```

One document stays untranslated **on purpose and by name**: `SHOWCASE_100` is blocked by defect #656 —
its generator writes one shared card list into both files and distinguishes them by the header only
(54% Cyrillic in the "EN" one). Translating the frame while leaving the cards Russian is exactly the
half-translated state this release is about removing.

## Verify it yourself

```bash
python3 tools/docs_lang_map.py --check        # no half-translations, no lying names
make xray-check                               # #652 slice regression + Go SKIP
bash tools/release_canary.sh v2.8.30          # the published archive, checked as a user
```
