import json
import os
import subprocess
import sys

from conftest import FIXTURES, PRODUCTS, ROOT, SAMPLES


def run_cli(*args, stdin=None, cwd=ROOT):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "pipeline"), "PYTHONIOENCODING": "utf-8"}
    env.pop("INGREDIENTGUARD_LLM_PROVIDER", None)
    proc = subprocess.run(
        [sys.executable, "-m", "ingredientguard", *args],
        input=stdin.encode("utf-8") if stdin is not None else None,
        capture_output=True, env=env, cwd=cwd, timeout=60,
    )
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")


def test_analyze_text_json():
    code, out, _ = run_cli("analyze", "--text", "Ingredients: oats, honey, salt", "--dataset", str(SAMPLES))
    assert code == 0
    report = json.loads(out)
    assert report["grade"] in "ABCDE" and report["summary"]["total"] == 3


def test_stdin_json_protocol_with_unicode():
    request = {"text": "Crème fraîche, sucre de canne, salt", "dataset": str(SAMPLES),
               "profile": {"dairyFreeFocus": True, "strictness": "strict"}, "threshold": 0.9}
    code, out, _ = run_cli("analyze", "--stdin-json", stdin=json.dumps(request, ensure_ascii=False))
    assert code == 0
    report = json.loads(out)
    assert report["settings"]["profile"]["strictness"] == "strict"
    assert report["input"]["text"].startswith("Crème")


def test_product_json_and_markdown_files():
    code, out, _ = run_cli("analyze", "--file", str(PRODUCTS / "hazelnut-cocoa-spread.json"))
    report = json.loads(out)
    assert code == 0 and report["input"]["category"] == "spread"
    code, out, _ = run_cli("analyze", "--file", str(PRODUCTS / "chewy-granola-bar.md"))
    assert code == 0 and json.loads(out)["summary"]["unmatched"] >= 1


def test_text_format():
    code, out, _ = run_cli("analyze", "--file", str(PRODUCTS / "diet-cola.ingredients"), "--format", "text")
    assert code == 0 and "Score:" in out and "Breakdown:" in out


def test_input_error_exit_code_and_json_error():
    code, out, err = run_cli("analyze", "--text", "May contain nuts.")
    assert code == 2
    assert json.loads(out)["error"]["type"] == "InputError"
    assert "No ingredients" in err


def test_missing_dataset_exit_code(tmp_path):
    code, out, _ = run_cli("analyze", "--text", "sugar", "--dataset", str(tmp_path / "missing"))
    assert code == 3 and json.loads(out)["error"]["hint"]


def test_malformed_stdin_request():
    code, out, _ = run_cli("analyze", "--stdin-json", stdin="{not json")
    assert code == 2 and json.loads(out)["error"]["type"] == "InputError"


def test_invalid_barcode_fails_without_network():
    code, out, _ = run_cli("analyze", "--barcode", "12ab")
    assert code == 2 and "barcode" in json.loads(out)["error"]["message"].lower()


def test_build_db_and_validate(tmp_path):
    db = tmp_path / "ig.sqlite"
    code, out, _ = run_cli("build-db", "--source", str(SAMPLES), "--out", str(db))
    assert code == 0 and db.exists()
    code, out, _ = run_cli("validate", "--dataset", str(db))
    assert code == 0 and json.loads(out)["counts"]["ingredients"] > 100
    code, out, _ = run_cli("analyze", "--text", "sugar, E330", "--dataset", str(db))
    assert code == 0 and json.loads(out)["summary"]["matched"] == 2


def test_ingest_commands(tmp_path):
    out_json = tmp_path / "off.json"
    code, _, err = run_cli("ingest-off", "--ingredients", str(FIXTURES / "off_ingredients_sample.txt"),
                           "--additives", str(FIXTURES / "off_additives_sample.txt"), "--out", str(out_json))
    assert code == 0, err
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["ingredients"] and data["additives"]


def test_locale_flag_and_hebrew_stdin():
    request = {"text": "סוכר, שמן דקלים, מלח", "dataset": str(SAMPLES), "locale": "he"}
    code, out, _ = run_cli("analyze", "--stdin-json", stdin=json.dumps(request, ensure_ascii=False))
    report = json.loads(out)
    assert code == 0 and report["summary"]["unmatched"] == 0
    assert report["settings"]["locales"] == ["en", "he"]
    code, out, _ = run_cli("analyze", "--text", "sugar", "--locale", "xx")
    assert code == 2 and json.loads(out)["error"]["type"] == "InputError"
