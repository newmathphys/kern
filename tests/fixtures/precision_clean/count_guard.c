// БЛИЗНЕЦ «ЧИСТО» к правилу off-by-one по ёмкости (#770).
// ИЗМЕРЕНО на microsoft/mimalloc v3 (src/alloc/free.c, src/alloc/page.c):
// там `count <= max_count` — это ЗАЩИТА ОТ ЦИКЛА при обходе связного списка
// (double free), а не граница массива: по `count` ничего не индексируется,
// `count == max_count` легитимен (список ровно полон), а нарушение ловится
// отдельной проверкой `if (count > max_count)`.
// Гейт обязан молчать: если это перестанет быть так, правило снова начнёт
// обвинять аллокаторы.
typedef struct block_s { struct block_s* next; } block_t;

int list_len_guarded(block_t* head, unsigned capacity)
{
    unsigned max_count = capacity;
    unsigned count = 0;
    block_t* cur = head;
    while (cur != 0 && count <= max_count) {   // страж цикла, НЕ индекс
        count++;
        cur = cur->next;
    }
    if (count > max_count) {
        return -1;   // повреждённый список: названный отказ, не обвинение
    }
    return (int)count;
}
