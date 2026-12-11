# Live LLM Translation Runs

## Status

Живий прогін не виконувався (`ANTHROPIC_API_KEY` не задано в середовищі на момент виконання задачі).

## Configured Live Suite

Тест [`tests/test_llm_live.py`](../tests/test_llm_live.py) (маркер `@pytest.mark.live`) налаштований на запуск циклу самовиправлення `SelfHealingTranslator` із `AnthropicClient(model="claude-sonnet-5-5")` (підтримує також `claude-opus-5-5` через змінну `COBOL_PARITY_LIVE_MODEL`) лише з COBOL-джерелом і контрактом (без готових Java-файлів) по всіх 6 пастках:

| Gotcha | COBOL | Клас | Стан |
|---|---|---|---|
| `01_truncation` | `g01_trunc.cbl` | `LiveG01` | не запускався |
| `02_silent_overflow` | `g02_ovf.cbl` | `LiveG02` | не запускався |
| `03_unsigned_sign` | `g03_sign.cbl` | `LiveG03` | не запускався |
| `04_intermediate_precision` | `g04_prec.cbl` | `LiveG04` | не запускався |
| `05_ebcdic_collation` | `g05_ebcdic.cbl` | `LiveG05` | не запускався |
| `06_comp3_packed` | `g06_comp3.cbl` | `LiveG06` | не запускався |

## Як запустити за наявності ключа

```bash
export ANTHROPIC_API_KEY="..."
.venv/bin/pytest -m live -s tests/test_llm_live.py
```
