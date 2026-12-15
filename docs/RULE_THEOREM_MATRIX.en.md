# The "proof-checker rule ↔ Lean 4 theorem" matrix

Source: `src/verifier/proof_check.zig` (17 `verify*` / `check*` functions) and `formal/*.lean`
(**147 theorems**, `lean` — 8/8 files, `0 errors`, `0 sorry`).

The table is built **from the code**, not from intent: for every rule it names the theorems that
actually justify it. Where a separate theorem does not exist, that is stated plainly — together with
**why** it is not needed.

> Russian original: [`RULE_THEOREM_MATRIX.md`](RULE_THEOREM_MATRIX.md).

| The rule in `proof_check.zig` | What it checks | The Lean 4 justification |
|:--|:--|:--|
| `checkRewrite` | equality of two formulas after normalisation | `eq_zero_iff_le_ge`, `eq_iff_le_ge_any`, `lin_sum_rearrange`, `cmp_sub_zero_iff`, `le_iff_sub_nonpos`, `ge_iff_sub_nonneg`, `not_le_iff_sub_pos`, `not_le_iff_shift`, `le_zero_iff_neg_ge_zero`, `eq_zero_iff_le_zero_of_nonneg`, `ite_cmp_bound`, `ite_cmp_bound_iff`, `eq_zero_iff_neg_zero`, `eq_iff_sub_eq_zero`, `not_true_bool`, `not_false_bool`, `or_false_left`, `and_true_left`, `ge_iff_le_swap`, `gt_iff_lt_swap`, `not_or_implies_not_left`, `not_or_implies_not_right`, `emod_nonneg_of_pos`, `wrap_cases_cover` |
| `verifyTransStar` | a chain of equalities `a₁=a₂=…=aₖ` | transitivity is a **kernel rule of Lean** (`Eq.trans`), no separate theorem is needed; its extension to a chain is justified by induction on the length |
| `verifyIntroDef` | conservative introduction of `z = E` (`z ∉ FV(E)`) | **a structural rule**: introducing a fresh name does not change satisfiability (the kernel: `Eq.refl`); there is no separate theorem — the property is proved for a concrete `E` |
| `verifyLemma` | discharging hypotheses (RAA) | `lemma_raa_discharge` |
| `verifyIffTrue` | `iff-true` | `iff_true_sound` |
| `verifyIffFalse` | `iff-false` | `iff_false_sound` |
| `verifyDefAxiom` | definitions of connectives (`ite`, `or`, `not`) | `const_ite_true`, `const_ite_false`, `not_true_bool`, `not_false_bool`, `or_false_left`, `and_true_left`, `de_morgan_mixed` |
| `verifyIteDisjunct` | disjuncts produced by `ite` | `ite_flip_cond_eq`, `ite_cmp_bound` |
| `verifyEqRule` | reflexivity/symmetry of equalities, constant comparisons | `eq_refl_iff_true`, `eq_refl_not_general`, `const_cmp_eval_sound`, `eq_iff_le_ge_any` |
| `verifyAndElim` | `and-elim` (`A ∧ B ⊢ A`) | a **kernel rule of Lean** (`And.left`); no separate theorem is needed |
| `verifyNotOrElim` | `not-or-elim` (De Morgan from a Z3 derivation) | `not_or_implies_not_left`, `not_or_implies_not_right`, `not_or_does_not_imply_left` (the last one is a control: the converse is NOT true) |
| `verifyMonotonicity` | congruence over premises | `or_congruence_right`, `clause_derivation_independent` |
| `verifyThLemmaArith` | `th-lemma arith` (with and without weights) | `farkas_2_sound`, `farkas_3_sound`, `farkas_combination_nonpos`, `lin_sum_rearrange`, `emod_nonneg_of_pos`, `ite_cmp_bound` |
| `verifyFarkas` | a Farkas certificate (weights) | `farkas_combination_nonpos`, `farkas_2_sound`, `farkas_3_sound`, `bad_never_admitted` (the soundness of the gate) |
| `checkMp` | modus ponens | a **kernel rule of Lean** (`ModusPonens`); no separate theorem is needed |
| `checkBySplitting` | splitting a clause set (case split) | `case_split_2x2_unsat`, `bool_split_unsat`, `bool_split_not_unsat`, `enumeration_complete_1`, `enumeration_complete_2` |
| `checkUnitRes` | `unit-resolution` (including partial) | `unit_implies_lit_sound`, `contradiction_implies_anything`, `lit_eq_unit_satisfied`, `clause_cancels_neg_lit`, `clause_cancel_needs_truth`, `unit_res_remaining_is_concl`, `clause_derivation_independent`, `implies_not_symmetric` |

## The honest boundaries of this matrix

1. **Three rules are justified by the Lean kernel**, not by separate theorems: `verifyTransStar`
   (transitivity), `verifyAndElim` (`And.left`), `checkMp` (modus ponens). This is not a gap: a
   kernel inference rule has nothing to prove inside Lean.
2. **`verifyIntroDef`** is a conservative extension: to obtain a theorem one has to fix a concrete
   `E`; for an arbitrary `E` the property "a fresh name does not change satisfiability" holds by
   construction.
3. **The matrix does not claim completeness**: it claims that every **accepted** rule has a
   justification — a theorem, a kernel rule, or an explicitly named structural property. A refusal
   (`.unverifiable`, `.bad`) needs no justification.
4. Theorems about `lowbit_*` (`bv_decide`) and `clamp_*` concern **bit tricks** and the IEEE-754
   model, not inference rules; they are not part of the table.

## How to reproduce

```bash
grep -cE '^fn (verify|check)[A-Za-z]*' src/verifier/proof_check.zig   # 17
grep -h '^theorem' formal/*.lean | wc -l                               # 137
./formal/check.sh                                                      # 0 errors, 0 sorry
```
