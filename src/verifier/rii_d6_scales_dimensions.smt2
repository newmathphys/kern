; D6: прямое сложение разрешено только для ratio (4) при равной размерности.
; Refutation: одновременно ratio/ratio + равная размерность + нарушение условия.
(set-logic ALL)
(declare-const scale_a Int)
(declare-const scale_b Int)
(declare-const dim_a_L Int)
(declare-const dim_b_L Int)
(assert (= scale_a 4))
(assert (= scale_b 4))
(assert (= dim_a_L dim_b_L))
(assert (or (< scale_a 4) (< scale_b 4) (not (= dim_a_L dim_b_L))))
(check-sat)
