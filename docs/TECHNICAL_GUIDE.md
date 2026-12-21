# Technical guide

## 1. What the tool does

```
Word (.docx) -> read & split -> AI extraction (+ self-check loop) -> Zephyr rules -> quality review -> CSV + Excel
```

1. **Read & split** (`docx_reader.py`, `splitter.py`): reads paragraphs and tables in document order and cuts the
   document into one text chunk per test case. A test case starts at a heading or bold line with a test key
   (e.g. `ORN-1234`) or "Test Case" / "TC". If nothing is found, the AI is asked where test cases start.
2. **AI extraction** (`extractor.py`, `llm.py`): the local model (Ollama) fills a fixed JSON form (`SCHEMA`) for one
   test case. Ollama's *structured output* forces valid JSON. The prompt tells the model to copy text exactly.
3. **Self-check**: Python counts the steps in the source and checks that every step's text exists in the source.
   If not, the problem is sent back to the AI, which tries again (`MAX_RETRIES`).
4. **Clean-up & Zephyr mapping**: removes labels the AI sometimes leaves ("Step 1:", "Expected:", "(data: ...)"),
   maps priority/status words with `PRIORITY_MAP` / `STATUS_MAP`, normalises folder paths and labels.
   If the document has no priority, the AI's suggestion is used and marked as such.
5. **Quality review** (`quality.py`): missing expected result, vague steps, duplicates (same content words),
   missing objective, Zephyr validation errors (`zephyr.py`).
6. **Export** (`zephyr.py`): `zephyr_import.csv` and `review.xlsx`. Each run is stored in `runs/`.
7. **Evaluation** (`evaluate.py`): when the sample documents are used, every field is compared with `ground_truth.json`.

The rule-based tool (`baseline.py`) is a replica of an earlier fixed-rule tool, used as the "before" comparison.

## 2. Files

| Path | Purpose |
|---|---|
| `app.py` | Flask web server and API (port 8501) |
| `web/` | Web page: `index.html`, `style.css`, `app.js` (no internet libraries) |
| `migrator/config.py` | **All settings**: model, workers, Zephyr values, mapping tables, reference figures |
| `migrator/extractor.py` | Prompt, JSON schema, clean-up, self-check |
| `migrator/accounts.py` | Demo sign-in: `users.txt` (max 10 accounts, PBKDF2 password hashes) and `activity_log.txt`. In production, replace with the company SSO login |
| `migrator/fixer.py` | AI Fix Assistant: prompt and schema for the **✨ Suggest fix** button (`/api/runs/<id>/case/<n>/suggest`) |
| `migrator/llm.py` | Ollama client (the only file that talks to the AI) |
| `migrator/pipeline.py` | Runs jobs in the background, saves runs, applies reviewer edits |
| `migrator/mock_llm.py` | Fake AI for automated tests only (`MIGRATOR_BACKEND=mock`) |
| `tools/generate_sample_data.py`, `tools/scenarios.py` | Creates the 20 sample documents and the answer key |
| `tools/run_batch.py` | Command-line conversion |
| `uninstall.bat`, `tools/uninstall.ps1` | Deep clean uninstaller (check / remove / verify). PowerShell cmdlets only, works under Smart App Control |
| `recovery.bat`, `tools/recovery.ps1`, `tools/reset_password.py` | Backup / restore / repair / password reset. Backups in `C:\AI-Testcase-Migrator-Backups` (with their own recovery.bat) |
| `tools/selftest.py` | Installation and accuracy check |

## 3. Common changes

| I want to... | Change |
|---|---|
| Use another model | `set MIGRATOR_MODEL=llama3.1:8b` (after `ollama pull llama3.1:8b`) or edit `config.py` |
| Map a new priority/status word | Add it to `PRIORITY_MAP` / `STATUS_MAP` in `config.py` |
| Support a new document layout | Usually nothing - the AI reads it. If test cases are not split correctly, adjust `KEY_RE` / `TITLE_RE` in `splitter.py` |
| Add a field (e.g. Estimated Time) | Add it to `SCHEMA` + `SYSTEM_PROMPT` (`extractor.py`), `TestCase` (`models.py`), `build_case`, `CSV_COLUMNS` / `rows_for` (`zephyr.py`) |
| Use a company AI server | Point `OLLAMA_URL` to it if it is Ollama-compatible, otherwise write a new client class in `llm.py` with the same `chat_json()` and `health()` methods |

## 4. Testing without a GPU

Automated tests (24 tests, about 10 seconds): `pip install pytest` then `python -m pytest -v`.
They use the mock AI automatically and never touch your real `users.txt`, `activity_log.txt` or `runs` folder.
On GitHub, `.github/workflows/ci.yml` runs the same tests on every push.

Manual run with the mock AI:

```bat
set MIGRATOR_BACKEND=mock
python tools\run_batch.py ai
```

The mock AI answers from the answer key and makes deliberate mistakes on about 10% of test cases, so the
self-correction loop, Zephyr export, quality review, evaluation and web pages can all be tested on any PC.
**Never present mock results as AI results.** The app shows "mock (test mode)" as the model name.

## 5. Known limits

- Sample data only. The real Xray export template at a company may have different field names; run a few real
  documents and check page 3 (the AI usually handles it without changes).
- The Zephyr CSV layout (continuation rows with empty Name) and the field mapping must be confirmed with one test
  import in the company Zephyr. If the company Zephyr has a separate "Test Data" step field, set
  `MERGE_TEST_DATA_INTO_STEP = False` and add a column.
- A 7B model can still make mistakes on very long or unusual test cases. They are flagged by the self-check; review
  flagged test cases before importing.
- Images inside Word documents are not transferred.

## 6. Ideas for the next phase

1. Import directly into Zephyr Scale through its REST API instead of a CSV (needs an API token from IT).
2. Accept Excel and PDF test specifications as input.
3. Run on a shared PC or server so several engineers can use it.
4. Reuse the engine (AI fills a fixed form + rules check it) for other documents: customer POs, delivery orders,
   BOM comparisons, quality reports.
