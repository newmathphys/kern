# INCIDENT RESPONSE

> What to do when it turns out KERN **lied**: it let wrong code through, rejected correct code, or the
> attestation was forged. The goal is not to "apologise" but to limit the damage quickly and
> verifiably.

> Russian original: [`INCIDENT_RESPONSE.md`](INCIDENT_RESPONSE.md).

## 1. Incident classes

| Class | Example | Severity |
|:--|:--|:--|
| **I-A. A false `T`** | the gates let through code that violates its contract | critical |
| **I-B. A false `F`** | correct code was rejected with a counterexample | high |
| **I-C. Artefact substitution** | the published binary does not match its attestation | critical |
| **I-D. Key compromise** | a signature was made by a foreign key with the same `kid` | critical |
| **I-E. Secret leak** | a key/token reached the repository or a log | high |
| **I-F. A false statement on the showcase** | a number/fact does not match a run | medium |

## 2. The first 24 hours

1. **Record the fact.** A minimal reproducible input + the version + `kernc --version` +
   `solver.version`.
2. **Limit the damage.** For I-A/I-C: mark the affected versions in the "Revoked releases" section
   below; for I-D: revoke the `kid` (`KEY_MANAGEMENT.md` §6).
3. **Do not "fix" silently.** First a failing test (`make canfail`), then the fix — otherwise the
   incident will repeat.
4. **Record the defect** in `docs/CAPABILITY_STATUS.md` (the next number) with the wording "what was
   claimed / what turned out / how it is proved".
5. **Update the gate.** Every incident must leave behind a check that catches the **class**, not the
   specific case.
6. **Re-sign** (`make seal`) and ship a patch release.

## 3. Revoked releases

| Version | Date | Reason | Recommendation |
|:--|:--|:--|:--|
| — | — | — | — |

The rule: a revoked release is **not deleted** and its tag **is not moved** — otherwise it becomes
impossible to tell what exactly was run.

## 4. What to tell the user

- The exact version and commit.
- The incident class and the affected scenarios.
- What is **not** affected.
- A temporary workaround (if one exists) and an ETA for the fix.
- A link to the defect in `CAPABILITY_STATUS.md`.

Do not say "fixed" until `make ci` and `make canfail` are green on a clean tree **and** the attestation
is re-signed.

## 5. Post-mortem (mandatory for I-A/I-C/I-D)

| Question | Why |
|:--|:--|
| Why did the gate not catch it? | otherwise the next incident will be the same one |
| Did the gate check the **class** or the specific case? | the class — yes; the case — no |
| Was the guard in CI? | a gate outside CI equals no gate |
| Was the claim checked by machine? | "by eye" is not a check |
| Who accepted the diff, and when? | accountability, not a blame hunt |

## 6. Lessons the project has already paid for

- `125/125` in the documentation against the actual `128/128` (the numbers AT THAT MOMENT; 151 now) —
  the guard did not see the tabular format.
- `33/40` without a note about the dataset reference — that is wording, not a number.
- An attestation that cannot be verified with an external key is decoration (#251).
- A missing signature counted as "not an error" — validity by absence of evidence (#251).
- The `scorecard-check` gate existed but was not in CI — a stale passport lived on the site (#232).

The conclusion: **a check that cannot be run and cannot be broken is not a check.** Every incident must
strengthen exactly that property.
