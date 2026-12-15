# Change policy after the baseline

The behaviour of `baseline-2026-11-30` (tag) is the reference. This page says what may change
without a release decision, and what may not. It exists so that the project cannot quietly grow
a new surface while calling it a bug fix.

## 1. What may change without a release decision

| Kind | Condition | Enforcement |
|---|---|---|
| **Bug fix** | a defect in KERN itself, **with a can-fail case that fails before and passes after** | `make canfail --only <case>`; the case is registered in `tools/registry.py` |
| **Documentation fix** | text disagrees with the tree | `contract-check`, `claims-audit`, `docs-parity`, `matrix-check`, `scorecard-check` |
| **Response to an external signal** | a maintainer answered, a fix landed upstream, a report was closed | `docs/HUNT_LOG.md` entry with the measured outcome |
| **Precision fix of a detector** | it removed a false finding, and the shape is pinned as a calibration case | self-test points in `hunt_filter` / `rust_laws_extra` |

Every one of these leaves the **verdict vocabulary unchanged**: `PROVEN`, `REFUTED`, `SKIP`,
`UNKNOWN` keep their meaning, and the contract's counters are regenerated, not edited by hand.

## 2. What requires an explicit release decision

* a **new detector or a new law** (it changes what the tool claims to find);
* a **new language** or a new supported compiler range (see `COMPATIBILITY_POLICY.md`);
* any change to **what a verdict means** (e.g. calling a shape match `CONFIRMED`);
* a change to the **trust boundaries** list in `KNOWN_LIMITATIONS.md` that weakens a guarantee;
* raising `SUPPORTED` ranges in `tools/env_snapshot.py`.

The decision is recorded in `CHANGELOG.md` **before** the code lands, with the reason and the
measurement that justifies it — not after, as a description of what happened.

## 3. How the policy is checked, not just written

| Rule | Gate |
|---|---|
| every CHECK goal is proven able to fail | `evidence-index-check --strict` (227/227 today) |
| the contract matches the tree | `contract-check` |
| the environment matches the declared policy | `matrix-check` (fails outside `SUPPORTED`) |
| no goal is orphaned from CI | `orphan-gates-check` (109/109) |
| counters in prose match `facts.json` | `metrics-guard`, `claims-audit` |
| the whole path still works end to end | `hero-path-check` |

## 4. What "frozen" does not mean

Frozen does **not** mean unmaintained. Reports still get answered, detectors still get precision
fixes, and the nightly contour still runs. Frozen means: **no new surface without a decision**,
and no silent change of what the tool asserts.
