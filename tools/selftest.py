"""
Self-test: checks that everything is installed and that the real AI model works.

  python tools/selftest.py

It converts 3 test cases from each of the 4 document layouts (12 in total)
and compares the result with the answer key. Takes about 1-3 minutes.
"""
import importlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OK, BAD = "[ OK ]", "[FAIL]"


def line(status, text):
    print(f"{status} {text}")


def main():
    print("=" * 64)
    print(" AI Test Case Migrator - self-test")
    print("=" * 64)
    print(f"Python {sys.version.split()[0]}")
    ok = True
    for pkg, mod in (("flask", "flask"), ("python-docx", "docx"), ("openpyxl", "openpyxl"), ("requests", "requests")):
        try:
            importlib.import_module(mod)
            line(OK, f"package {pkg}")
        except ImportError:
            line(BAD, f"package {pkg} missing - run setup.bat again")
            ok = False
    if not ok:
        return 1

    import requests
    from migrator import config
    from migrator.docx_reader import read_docx
    from migrator.evaluate import evaluate, load_truth
    from migrator.extractor import extract_case
    from migrator.llm import OllamaClient
    from migrator.splitter import split_blocks

    llm = OllamaClient()
    try:
        v = llm.http.get(f"{llm.url}/api/version", timeout=5).json().get("version", "?")
        line(OK, f"Ollama is running (version {v})")
    except Exception:
        line(BAD, "Ollama is not running. Open the Ollama app from the Start menu and try again.")
        return 1
    h = llm.health()
    if not h["model_ready"]:
        line(BAD, f"Model {llm.model} is not downloaded. Run:  ollama pull {llm.model}")
        print("      Models found:", ", ".join(h["models"]) or "none")
        return 1
    line(OK, f"AI model {llm.model} is downloaded")

    if not config.GROUND_TRUTH.exists():
        line(BAD, "Sample data missing - run:  python tools/generate_sample_data.py")
        return 1
    truth = load_truth()
    picks = {"A": "TS-ORN-001", "B": "TS-ORN-002", "C": "TS-ORN-005", "D": "TS-ORN-008"}
    print("\nLoading the model into the graphics card (first time can take 10-30 s)...")
    t0 = time.time()
    llm.warm_up()
    print(f"Model loaded in {time.time() - t0:.0f} s")
    try:
        ps = llm.http.get(f"{llm.url}/api/ps", timeout=5).json().get("models", [])
        for m in ps:
            size, vram = m.get("size", 0), m.get("size_vram", 0)
            pct = 100 * vram / size if size else 0
            status = OK if pct > 90 else BAD
            line(status, f"{m.get('name')}: {pct:.0f}% on the GPU" + ("" if pct > 90 else
                 "  <- slow! Close other GPU programs or use a smaller model"))
    except Exception:
        pass

    print("\nConverting 12 test cases (3 from each layout)...")
    cases, docs, times = [], [], []
    for layout, prefix in picks.items():
        f = next(config.SAMPLE_DOCS.glob(prefix + "*.docx"))
        docs.append(f.name)
        context, chunks = split_blocks(read_docx(f))
        for ch in chunks[:3]:
            t = time.time()
            try:
                c = extract_case(llm, ch.text, context, f.name)
            except Exception as e:
                line(BAD, f"AI error: {e}")
                return 1
            times.append(time.time() - t)
            cases.append(c)
            print(f"   layout {layout}  {c.source_key or '?':9s} {len(c.steps)} steps  {times[-1]:5.1f} s"
                  f"{'  (self-corrected)' if c.attempts > 1 else ''}")
    keys = {c.source_key for c in cases}
    sub = [t for t in truth if t["key"] in keys]
    ev = evaluate([c.to_dict() for c in cases], sub)
    print("\nAccuracy on these 12 test cases:")
    for k, v in ev["fields"].items():
        print(f"   {k:28s} {v:5.1f}%")
    print(f"   {'OVERALL field accuracy':28s} {ev['field_accuracy']:5.1f}%")
    for e in ev["errors"][:10]:
        print(f"   difference: {e['key']} {e['field']}: {e['detail']}")
    avg = sum(times) / len(times)
    est = avg * 500 / max(1, config.WORKERS) / 60 * 1.6   # parallel speed-up is not perfect
    print(f"\nAverage {avg:.1f} s per test case. Estimated full run (500 cases, {config.WORKERS} workers): ~{est:.0f} min")
    verdict = ev["field_accuracy"] >= 95
    print("\n" + ("RESULT: PASS - ready for the demo." if verdict else
                  "RESULT: CHECK - accuracy below 95%. Send this output to Claude for tuning."))
    print("=" * 64)
    return 0 if verdict else 2


if __name__ == "__main__":
    sys.exit(main())
