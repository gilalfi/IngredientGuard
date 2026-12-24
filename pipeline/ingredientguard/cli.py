"""Command-line interface.

    python -m ingredientguard analyze --text "Ingredients: oats, honey, salt"
    python -m ingredientguard analyze --file data/samples/products/diet-cola.ingredients --format text
    python -m ingredientguard analyze --stdin-json < request.json      # used by the VS Code extension
    python -m ingredientguard build-db --source data/samples --out build/ingredientguard.sqlite
    python -m ingredientguard ingest-off --ingredients ingredients.txt --additives additives.txt --out build/off.json
    python -m ingredientguard ingest-usda --food-csv food.csv --category-csv food_category.csv --out build/usda.json
    python -m ingredientguard validate --dataset data/samples

Exit codes: 0 ok, 1 unexpected error, 2 input error, 3 dataset error, 4 network error.
With `--format json` (the default) errors are also printed to stdout as {"error": {...}}.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .analyze import AnalysisOptions, analyze_text
from .errors import IngredientGuardError, InputError
from .llm import LLMConfig
from .matcher import DEFAULT_THRESHOLD
from .product_input import ProductInfo, fetch_barcode, load_input_file, product_from_json
from .scoring import HealthProfile
from .store import DatasetStore, merge_stores

PACKAGE_DIR = Path(__file__).resolve().parent
_ENV_PREFIXES = ("INGREDIENTGUARD_", "OPENAI_API_KEY")


def default_dataset_path() -> Path:
    env = os.environ.get("INGREDIENTGUARD_DATASET")
    if env:
        return Path(env)
    for candidate in (PACKAGE_DIR.parent.parent / "data" / "samples", PACKAGE_DIR.parent.parent.parent / "data" / "samples",
                      Path.cwd() / "data" / "samples"):
        if candidate.exists():
            return candidate
    return Path("data/samples")


def load_dotenv(path: Path) -> None:
    """Minimal .env loader (only IngredientGuard/OpenAI keys, never overrides the real environment)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key.startswith(_ENV_PREFIXES) and key not in os.environ and value:
            os.environ[key] = value


def _bool_arg(parser: argparse.ArgumentParser, name: str, help_text: str) -> None:
    parser.add_argument(f"--{name}", dest=name.replace("-", "_"), action=argparse.BooleanOptionalAction, default=None, help=help_text)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ingredientguard", description="Explainable, dataset-grounded ingredient scoring.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    a = sub.add_parser("analyze", help="Analyze an ingredient list")
    src = a.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="Raw ingredient text")
    src.add_argument("--file", help="A .ingredients/.txt, .json (product) or .md file")
    src.add_argument("--barcode", help="Look up a barcode on Open Food Facts (network)")
    src.add_argument("--stdin-json", action="store_true", help="Read a JSON request from stdin (extension protocol)")
    a.add_argument("--dataset", help="Dataset dir/.json/.sqlite (default: data/samples)")
    a.add_argument("--threshold", type=float, help=f"Fuzzy match threshold 0.5-1.0 (default {DEFAULT_THRESHOLD})")
    _bool_arg(a, "prefer-minimally-processed", "Weight processing level more heavily")
    _bool_arg(a, "flag-added-sugars", "Penalize added sugars")
    _bool_arg(a, "dairy-free-focus", "Penalize dairy ingredients")
    a.add_argument("--strictness", choices=["relaxed", "balanced", "strict"])
    a.add_argument("--locale", default=None, help="Label language: auto (default), en, he, or a comma list")
    a.add_argument("--llm-provider", choices=["none", "ollama", "openai"])
    a.add_argument("--llm-endpoint")
    a.add_argument("--llm-model")
    a.add_argument("--llm-timeout-ms", type=int)
    a.add_argument("--no-alternatives", action="store_true", help="Skip catalog/tip suggestions")
    a.add_argument("--format", choices=["json", "text"], default="json")
    a.add_argument("--pretty", action="store_true", help="Indent JSON output")

    b = sub.add_parser("build-db", help="Build a SQLite (or merged JSON) dataset from one or more sources")
    b.add_argument("--source", action="append", required=True, help="Dataset dir/.json/.sqlite (repeatable; earlier wins)")
    b.add_argument("--out", required=True, help="Output .sqlite or .json path")

    o = sub.add_parser("ingest-off", help="Convert Open Food Facts taxonomy files to the IngredientGuard schema")
    o.add_argument("--ingredients", help="OFF ingredients taxonomy (ingredients.txt)")
    o.add_argument("--additives", help="OFF additives taxonomy (additives.txt)")
    o.add_argument("--lang", default="en")
    o.add_argument("--out", required=True)

    u = sub.add_parser("ingest-usda", help="Convert USDA FoodData Central CSVs to the IngredientGuard schema")
    u.add_argument("--food-csv", required=True)
    u.add_argument("--category-csv", required=True)
    u.add_argument("--data-types", default="foundation_food,sr_legacy_food")
    u.add_argument("--out", required=True)

    v = sub.add_parser("validate", help="Load a dataset and report counts, warnings and alias collisions")
    v.add_argument("--dataset")
    return p


def _request_from_args(args) -> dict:
    profile = {k: v for k, v in {
        "prefer_minimally_processed": args.prefer_minimally_processed,
        "flag_added_sugars": args.flag_added_sugars,
        "dairy_free_focus": args.dairy_free_focus,
        "strictness": args.strictness,
    }.items() if v is not None}
    llm = {k: v for k, v in {"provider": args.llm_provider, "endpoint": args.llm_endpoint,
                             "model": args.llm_model, "timeout_ms": args.llm_timeout_ms}.items() if v is not None}
    req = {"dataset": args.dataset, "threshold": args.threshold, "profile": profile, "llm": llm,
           "alternatives": not args.no_alternatives, "locale": args.locale}
    if args.text is not None:
        req["text"] = args.text
    elif args.file:
        req["file"] = args.file
    elif args.barcode:
        req["barcode"] = args.barcode
    return req


def _read_stdin_request() -> dict:
    raw = sys.stdin.buffer.read().decode("utf-8")
    try:
        req = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"Malformed JSON request on stdin: {exc.msg}.") from exc
    if not isinstance(req, dict):
        raise InputError("JSON request must be an object.")
    return req


def run_request(req: dict) -> dict:
    dataset_path = Path(req["dataset"]) if req.get("dataset") else default_dataset_path()
    store = DatasetStore.load(dataset_path)
    threshold = req.get("threshold")
    try:
        threshold = DEFAULT_THRESHOLD if threshold is None else float(threshold)
    except (TypeError, ValueError) as exc:
        raise InputError(f"Invalid threshold '{threshold}'.") from exc
    profile = HealthProfile.from_dict(req.get("profile"))
    llm = LLMConfig.from_dict(req.get("llm"))
    locale = str(req.get("locale") or "auto")
    if req.get("alternatives", True):
        options = AnalysisOptions.for_dataset(dataset_path, threshold=threshold, profile=profile, llm=llm, locale=locale)
    else:
        options = AnalysisOptions(threshold=threshold, profile=profile, llm=llm, locale=locale)

    product_req = req.get("product") if isinstance(req.get("product"), dict) else {}
    info = ProductInfo(name=product_req.get("name"), category=product_req.get("category"), barcode=product_req.get("barcode"))
    if req.get("text") is not None:
        text, source = req["text"], req.get("source", "text")
        if not isinstance(text, str):
            raise InputError("'text' must be a string.")
    elif req.get("product_json") is not None:
        text, info = product_from_json(req["product_json"])
        source = "product-json"
    elif req.get("file"):
        text, info, source = load_input_file(req["file"])
    elif req.get("barcode"):
        text, info = fetch_barcode(str(req["barcode"]))
        source = "barcode"
    else:
        raise InputError("Request must contain one of: text, product_json, file, barcode.")
    if info.category:
        from .alternatives import normalize_category
        info.category = normalize_category(info.category)
    telemetry_ctx = _telemetry_from_request(req.get("telemetry"))
    return analyze_text(text, store, options, info, source, telemetry=telemetry_ctx)


def _telemetry_from_request(spec: object) -> "object | None":
    """Build a TelemetryContext from the request's optional `telemetry` block.

    Absent or malformed -> None (silent no-op, preserving the CLI-silent-in-v1
    contract). Never raises: a bad telemetry block must not break analysis.
    """
    if not isinstance(spec, dict):
        return None
    session_id = str(spec.get("session_id") or "").strip()
    if not session_id:
        return None
    try:
        from .telemetry.context import TelemetryContext
        from .telemetry.sinks import StderrCollector
    except Exception:
        return None

    def _as_int(value: object) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    try:
        return TelemetryContext(
            collector=StderrCollector(),
            session_id=session_id,
            extension_version=str(spec.get("extension_version") or "unknown"),
            capture_raw_text=bool(spec.get("capture_raw_text", False)),
            trigger=str(spec.get("trigger") or "unknown"),
            input_source=str(spec.get("input_source") or "unknown"),
            cache_outcome=str(spec.get("cache_outcome") or "miss"),
            spawn_latency_ms=_as_int(spec.get("spawn_latency_ms")),
        )
    except Exception:
        return None


def format_text(report: dict) -> str:
    lines = [
        f"IngredientGuard {report['engine']['version']}  |  dataset {report['engine']['dataset_version']}",
        f"Product: {report['input'].get('name') or '(unnamed)'}",
        f"Score: {report['score']}/100   Grade: {report['grade']}",
    ]
    lines += [f"[{a['level'].upper()}] {a['message']}" for a in report.get("alerts", [])]
    lines += ["", "Breakdown:"]
    for c in report["breakdown"]:
        state = "" if c["enabled"] else "  (disabled)"
        lines.append(f"  {c['label']:<28} {c['points']:>+6.1f}{state}")
    lines += ["", "Ingredients:"]
    for row in report["ingredients"]:
        indent = "  " * (row["depth"] + 1)
        if not row["scored"]:
            lines.append(f"{indent}[{row['status']}] {row['raw'][:60]}")
            continue
        entry = row["entry"]
        target = f"-> {entry['name']} (NOVA {entry['nova']})" if entry else ""
        lines.append(f"{indent}[{row['status']:<9}] {row['raw'][:50]:<50} {target}")
    for title, items in (("Notes", report["notes"]), ("Statements", report["statements"]),
                         ("Warnings", report["warnings"]), ("Tips", [t["tip"] for t in report["alternatives"]["tips"]])):
        if items:
            lines += ["", f"{title}:"] + [f"  - {i}" for i in items]
    if report["alternatives"]["products"]:
        lines += ["", "Cleaner alternatives:"]
        lines += [f"  - {p['name']}: {p['score']} ({p['grade']})" for p in report["alternatives"]["products"]]
    llm = report["llm"]
    if llm["status"] != "disabled":
        lines += ["", f"LLM ({llm['status']}, advisory only): {llm.get('explanation') or '; '.join(llm['errors'])}"]
    return "\n".join(lines)


def _emit(obj: dict, pretty: bool) -> None:
    data = json.dumps(obj, ensure_ascii=False, indent=2 if pretty else None)
    sys.stdout.buffer.write(data.encode("utf-8") + b"\n")
    sys.stdout.flush()


def _write_dataset(store: DatasetStore, out: Path) -> None:
    if out.suffix.lower() == ".json":
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(store.to_json_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        store.write_sqlite(out)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(Path.cwd() / ".env")
    args = build_parser().parse_args(argv)
    json_errors = args.command == "analyze" and args.format == "json"
    try:
        if args.command == "analyze":
            req = _read_stdin_request() if args.stdin_json else _request_from_args(args)
            report = run_request(req)
            if args.format == "text":
                sys.stdout.buffer.write((format_text(report) + "\n").encode("utf-8"))
            else:
                _emit(report, args.pretty)
        elif args.command == "build-db":
            store = merge_stores([DatasetStore.load(s) for s in args.source])
            _write_dataset(store, Path(args.out))
            print(f"Wrote {args.out}: {store.counts()} (dataset {store.version})")
        elif args.command == "ingest-off":
            from .ingest.off_taxonomy import ingest_off

            if not args.ingredients and not args.additives:
                raise InputError("Provide --ingredients and/or --additives.")
            store = ingest_off(args.ingredients, args.additives, lang=args.lang)
            _write_dataset(store, Path(args.out))
            print(f"Wrote {args.out}: {store.counts()}")
        elif args.command == "ingest-usda":
            from .ingest.usda_fdc import ingest_usda

            store = ingest_usda(args.food_csv, args.category_csv, data_types=args.data_types.split(","))
            _write_dataset(store, Path(args.out))
            print(f"Wrote {args.out}: {store.counts()}")
        elif args.command == "validate":
            store = DatasetStore.load(args.dataset or default_dataset_path())
            _emit({"version": store.version, "counts": store.counts(), "warnings": store.warnings,
                   "collisions": store.collisions}, pretty=True)
        return 0
    except IngredientGuardError as exc:
        return _fail(exc.to_dict(), exc.exit_code, json_errors)
    except Exception as exc:  # last-resort boundary so the extension always gets parseable output
        return _fail({"type": type(exc).__name__, "message": str(exc), "hint": "This is a bug; please report it."}, 1, json_errors)


def _fail(error: dict, code: int, as_json: bool) -> int:
    if as_json:
        _emit({"error": error}, pretty=False)
    hint = f" Hint: {error['hint']}" if error.get("hint") else ""
    sys.stderr.write(f"ingredientguard: {error['message']}{hint}\n")
    return code
