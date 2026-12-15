package p

// #732 (charmbracelet/crush): Go-функция с ОДИНОЧНЫМ результатом
// (`func f(...) int {`) не регистрировалась вовсе — склейка многострочных
// сигнатур, начатая строкой `package p`, проглатывала строку `func` как
// продолжение. Замер до правки: `func f(a int) int` -> 0 функций,
// `func f(a int) (int, error)` -> 1. Оба тела ниже ЧИСТЫЕ: любая находка
// здесь — ложное обвинение, а «checked 0» — вакуумный гейт.
func Clamp(v int, lo int, hi int) int {
	if v < lo {
		return lo
	}
	if v > hi {
		return hi
	}
	return v
}

func SingleResult(a int, b int) int {
	if a > b {
		return a
	}
	return b
}

// #733 (charmbracelet/crush, internal/ui/chat/assistant.go::renderPlanBox):
// `flag = flag || cmp` ВНУТРИ немоделируемого `for … range` НЕ делает
// `if !flag` мёртвой ветвью — цикл может не выполниться ни разу. До правки
// правило #196 добавляло безусловный путь `(not (= flag 0))` и рождало ложный
// [DEAD BRANCH]. Фикстура чистая: любая находка = регресс #733.
func AnyDifferent(items []int, other int) int {
	flag := false
	for _, it := range items {
		flag = flag || other != it
	}
	if !flag {
		return 0
	}
	return other
}
