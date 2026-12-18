; ДЕФЕКТ #762 (A4): ПОВРЕЖДЁННЫЙ вывод — чекер обязан ОТКАЗАТЬ, а не упасть.
; Файл лежит рядом с кодом, потому что `@embedFile` не выходит за пределы пакета.
(set-logic QF_LIA)
(declare-const x Int)
(declare-const y Int)
(assert (> x 0))
(assert (= y (+ x 1)))
(check-sat)
