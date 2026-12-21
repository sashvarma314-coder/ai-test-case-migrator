# AI Test Case Migrator

An offline AI tool that converts Word test specifications into Zephyr Scale import files, checks every answer with Python rules, and flags quality problems for a person to review.

![Review page after the real model run](docs/images/review-real-run.png)

## Results

Measured on 500 synthetic test cases in 20 Word documents and 4 layouts, scored against an answer key.

| | AI converter | Rule-based tool |
| --- | --- | --- |
| Test cases converted | 500 / 500 | 315 / 500 |
| Test cases with every field correct | 100% | 63% |
| Hidden quality problems found | 28 / 28, no false alarms | 0 / 28 |
| Processing time | 17 min 03 s | a few seconds |

Including human review, I estimate about 73 minutes, compared with 3,360 minutes by hand. The manual figure comes from an earlier improvement project, and the estimate assumes 2 minutes of review for each flagged case.

![Accuracy check against the answer key](docs/images/accuracy-real-run.png)

## The problem

Moving test cases from Jira Xray to Zephyr Scale means rewriting every field and step into Zephyr's import format. An existing rule-based script read only one document layout, skipped the rest and did not check quality.

## How it works

**The AI reads, Python decides.** The model handles different layouts and wording. Everything that must be exact is done in plain Python.

```mermaid
flowchart LR
    W[Word files] --> S[Read and split]
    S --> A[Local AI fills a JSON form]
    A --> C{Self-check}
    C -- problem found --> A
    C -- pass --> Z[Zephyr rules]
    Z --> Q[Quality review]
    Q --> O[Zephyr CSV and Excel review file]
```

## Features

- Reads different Word layouts without new code for each template
- Checks step counts and confirms that the text exists in the source, then retries if a check fails
- Validates priority, status, folder, labels and requirement links in Python
- Flags missing expected results, vague steps, duplicates and missing priorities
- Suggests fixes that a person must accept, edit or reject
- Records who converted or changed what, with local sign-in and hashed passwords
- Runs offline through Ollama, so no data leaves the laptop

![The AI Fix Assistant suggesting a clearer step, in demo mode](docs/images/ai-fix-assistant.png)

## Tech stack

| Area | Tools |
| --- | --- |
| AI | Ollama, qwen2.5:7b, structured JSON output |
| Backend | Python 3.11+, Flask, python-docx, openpyxl |
| Frontend | HTML, CSS, JavaScript |
| Testing | pytest (24 automated tests with a mock AI), GitHub Actions on Windows and Ubuntu |
| Operations | Windows launcher, PowerShell uninstall and recovery tools |

## Run it

**Demo mode, no GPU needed (Windows)**

```
git clone https://github.com/sashvarma314-coder/ai-test-case-migrator.git
cd ai-test-case-migrator
pip install -r requirements.txt
set MIGRATOR_BACKEND=mock&& python app.py
```

Then open http://localhost:8501.

**With the real AI model (Windows)**

1. Install Python 3.11 or newer, and Ollama.
2. Run `setup.bat`. It downloads the model, about 4.7 GB.
3. Run `selftest.bat` and check that it shows `RESULT: PASS`.
4. Open `launcher.pyw`.

**Command line:** `python tools/run_batch.py ai` converts all sample documents, and `python tools/run_batch.py baseline` runs the rule-based tool.

**Tests:** `pip install pytest`, then `python -m pytest -v`. They use a mock AI, so no GPU is needed. The real-model results above come from a separate run.

See the [technical guide](docs/TECHNICAL_GUIDE.md) for how the code is organised and how to change it.

## Limitations

- All test documents are synthetic. Real documents may contain layouts not covered here.
- The CSV follows the documented Zephyr Scale import fields, but has not been imported into a live Zephyr project yet.
- I wrote the answer key as part of this project, so scoring on independently labelled documents is a next step.
- The results come from one full run on one laptop (NVIDIA RTX 5070 Laptop GPU, 8 GB).

## Background

I built this during my IT internship at an electronics manufacturing company, upgrading an existing rule-based automation with AI. No company systems or data were used. I worked on the design, AI and rules pipeline, web interface, evaluation, launcher, scripts and documentation, and demonstrated it to the IT manager.

## License

MIT, see [LICENSE](LICENSE). The qwen2.5:7b model is downloaded separately under its own Apache 2.0 license.
