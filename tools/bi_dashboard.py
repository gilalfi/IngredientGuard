"""BI dashboard generator: read the v_bi_* views out of a telemetry store
and emit a self-contained HTML file with inline SVG charts.

    python tools/bi_dashboard.py --store ~/.ingredientguard/telemetry.sqlite \\
        --out docs/bi_dashboard.html

Design:
  * Zero runtime deps for the default path (stdlib only). Inline SVG for
    every chart — no CDN fetch, works offline by construction.
  * Optional `--duckdb` flag opens the sqlite file via DuckDB's
    sqlite_scanner so you can prototype heavier aggregations locally.
    Default path still works without DuckDB installed.
  * Opens the SQLite store read-only so running the generator against a
    live extension is safe.
"""
from __future__ import annotations

import argparse
import html
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

BI_VIEWS: tuple[str, ...] = (
    "v_bi_operational",
    "v_bi_coverage",
    "v_bi_unmatched_hotlist",
    "v_bi_lineage_flow",
    "v_bi_score_components",
    "v_bi_dataset_quality",
)


# ------------------------------------------------------------------ data load


def _open_reader(store_path: Path, use_duckdb: bool):
    if use_duckdb:
        try:
            import duckdb  # type: ignore
        except ImportError:
            sys.stderr.write("bi_dashboard: duckdb not installed, falling back to sqlite3\n")
        else:
            con = duckdb.connect()
            con.execute("INSTALL sqlite; LOAD sqlite;")
            con.execute(f"ATTACH '{store_path}' AS t (TYPE sqlite, READ_ONLY);")

            def _duck_fetch(view: str) -> list[dict]:
                rel = con.execute(f"SELECT * FROM t.{view}")
                cols = [d[0] for d in rel.description]
                return [dict(zip(cols, r)) for r in rel.fetchall()]

            return _duck_fetch, con

    # Read-only SQLite: file:...?mode=ro via URI.
    uri = f"file:{store_path.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row

    def _sqlite_fetch(view: str) -> list[dict]:
        rows = con.execute(f"SELECT * FROM {view}").fetchall()
        return [dict(r) for r in rows]

    return _sqlite_fetch, con


def load_views(store_path: Path, use_duckdb: bool = False) -> dict[str, list[dict]]:
    fetch, con = _open_reader(store_path, use_duckdb)
    try:
        return {view: fetch(view) for view in BI_VIEWS}
    finally:
        try:
            con.close()
        except Exception:
            pass


# ------------------------------------------------------------------ SVG helpers


def _line_chart_svg(
    title: str,
    points: Sequence[tuple[str, float]],
    *,
    width: int = 640,
    height: int = 220,
    y_label: str = "",
) -> str:
    if not points:
        return _empty_chart(title, "No data yet")
    xs = [p[0] for p in points]
    ys = [float(p[1]) for p in points]
    y_min, y_max = min(ys), max(ys)
    if y_min == y_max:
        y_min -= 1
        y_max += 1
    pad_l, pad_r, pad_t, pad_b = 48, 16, 28, 36
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    step = plot_w / max(1, len(xs) - 1)

    def _x(i: int) -> float:
        return pad_l + step * i if len(xs) > 1 else pad_l + plot_w / 2

    def _y(v: float) -> float:
        return pad_t + plot_h - (v - y_min) / (y_max - y_min) * plot_h

    path = " ".join(
        f"{'M' if i == 0 else 'L'}{_x(i):.1f},{_y(y):.1f}" for i, y in enumerate(ys)
    )
    dots = "".join(f'<circle cx="{_x(i):.1f}" cy="{_y(y):.1f}" r="2.5"/>' for i, y in enumerate(ys))
    x_labels = "".join(
        f'<text class="axis" x="{_x(i):.1f}" y="{height - 10}" text-anchor="middle">{html.escape(xs[i])}</text>'
        for i in range(len(xs))
        if i == 0 or i == len(xs) - 1 or i % max(1, len(xs) // 6) == 0
    )
    y_ticks = ""
    for frac in (0.0, 0.5, 1.0):
        v = y_min + (y_max - y_min) * frac
        y = pad_t + plot_h - frac * plot_h
        y_ticks += (
            f'<line class="grid" x1="{pad_l}" x2="{pad_l + plot_w}" y1="{y:.1f}" y2="{y:.1f}"/>'
            f'<text class="axis" x="{pad_l - 6}" y="{y + 4:.1f}" text-anchor="end">{v:.2f}</text>'
        )
    return (
        f'<figure><figcaption>{html.escape(title)}'
        f'{f" · <small>{html.escape(y_label)}</small>" if y_label else ""}</figcaption>'
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">'
        f'<rect class="plot" x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}"/>'
        f'{y_ticks}'
        f'<path class="series" d="{path}" fill="none"/>'
        f'{dots}'
        f'{x_labels}'
        f'</svg></figure>'
    )


def _bar_chart_svg(
    title: str,
    rows: Sequence[tuple[str, float]],
    *,
    width: int = 640,
    height: int = 260,
    value_formatter=lambda v: f"{v:.2f}",
) -> str:
    if not rows:
        return _empty_chart(title, "No data yet")
    labels = [r[0] for r in rows]
    values = [float(r[1]) for r in rows]
    v_max = max(values + [1e-9])
    v_min = min(values + [0.0, -1e-9])
    span = v_max - v_min if v_max != v_min else 1.0
    pad_l, pad_r, pad_t, pad_b = 160, 24, 16, 24
    plot_w = width - pad_l - pad_r
    bar_h = max(10, (height - pad_t - pad_b) / len(rows) - 6)

    bars = []
    for i, (label, value) in enumerate(zip(labels, values)):
        y = pad_t + i * (bar_h + 6)
        zero_x = pad_l + (-v_min / span) * plot_w if v_min < 0 else pad_l
        length = abs(value) / span * plot_w
        x = zero_x if value >= 0 else zero_x - length
        klass = "bar bar-neg" if value < 0 else "bar"
        bars.append(
            f'<rect class="{klass}" x="{x:.1f}" y="{y:.1f}" width="{length:.1f}" height="{bar_h:.1f}"/>'
            f'<text class="bar-label" x="{pad_l - 8}" y="{y + bar_h / 2 + 4:.1f}" text-anchor="end">{html.escape(label)}</text>'
            f'<text class="bar-value" x="{(x + length + 4) if value >= 0 else (x - 4):.1f}" y="{y + bar_h / 2 + 4:.1f}" '
            f'text-anchor="{"start" if value >= 0 else "end"}">{html.escape(value_formatter(value))}</text>'
        )
    return (
        f'<figure><figcaption>{html.escape(title)}</figcaption>'
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">'
        + "".join(bars)
        + '</svg></figure>'
    )


def _empty_chart(title: str, message: str) -> str:
    return (
        f'<figure class="empty"><figcaption>{html.escape(title)}</figcaption>'
        f'<p>{html.escape(message)}</p></figure>'
    )


def _table(title: str, rows: Iterable[dict], columns: Sequence[tuple[str, str]]) -> str:
    rows_list = list(rows)
    if not rows_list:
        return _empty_chart(title, "No rows yet")
    head = "".join(f"<th>{html.escape(label)}</th>" for _key, label in columns)
    body_rows = []
    for row in rows_list:
        cells = "".join(f"<td>{html.escape(_fmt_cell(row.get(key)))}</td>" for key, _ in columns)
        body_rows.append(f"<tr>{cells}</tr>")
    return (
        f'<figure><figcaption>{html.escape(title)}</figcaption>'
        f'<table><thead><tr>{head}</tr></thead><tbody>{"".join(body_rows)}</tbody></table>'
        f'</figure>'
    )


def _fmt_cell(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


# ------------------------------------------------------------------ render


def render_html(views: dict[str, list[dict]], *, store_path: Path, generated_at: str) -> str:
    operational = views.get("v_bi_operational", [])
    coverage = views.get("v_bi_coverage", [])
    unmatched = views.get("v_bi_unmatched_hotlist", [])
    flow = views.get("v_bi_lineage_flow", [])
    score_components = views.get("v_bi_score_components", [])
    dataset_quality = views.get("v_bi_dataset_quality", [])

    ops_points = [(str(r["day"]), float(r["analyses"] or 0)) for r in operational]
    hit_rate_points = [(str(r["day"]), float(r["cache_hit_rate"] or 0)) for r in operational]
    coverage_points = [(str(r["day"]), float(r["avg_coverage"] or 0)) for r in coverage]

    unmatched_rows = [
        (
            (r.get("sample_raw_text") or r.get("raw_text_hash", ""))[:48],
            int(r.get("occurrences") or 0),
        )
        for r in unmatched[:20]
    ]

    component_rows = [
        (str(r["component_key"]), float(r["avg_points"] or 0))
        for r in score_components
    ]

    charts = "".join(
        [
            _line_chart_svg("Daily analyses", ops_points, y_label="count per day"),
            _line_chart_svg("Cache hit rate", hit_rate_points, y_label="ratio (0–1)"),
            _line_chart_svg("Average dataset coverage", coverage_points, y_label="ratio (0–1)"),
            _bar_chart_svg(
                "Top unmatched (occurrences)",
                unmatched_rows,
                value_formatter=lambda v: f"{int(v)}",
            ),
            _bar_chart_svg("Average score component (points)", component_rows),
            _table(
                "Lineage flow (source → method → status)",
                flow,
                [
                    ("source", "Source"),
                    ("method", "Method"),
                    ("status", "Status"),
                    ("n", "n"),
                ],
            ),
            _table(
                "Dataset quality",
                dataset_quality,
                [
                    ("dataset_version", "Version"),
                    ("built_at", "Built at"),
                    ("ingredient_count", "Ingredients"),
                    ("additive_count", "Additives"),
                    ("heuristic_nova_ratio", "Heuristic NOVA %"),
                    ("times_used", "Times used"),
                ],
            ),
        ]
    )

    style = (
        "body{font-family:system-ui,-apple-system,sans-serif;margin:24px;color:#1a1a1a;background:#fafafa}"
        "h1{margin:0 0 4px 0;font-size:20px}"
        "header p{margin:0 0 24px 0;color:#555;font-size:13px}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:20px}"
        "figure{background:#fff;border:1px solid #e5e5e5;border-radius:8px;padding:12px;margin:0}"
        "figcaption{font-weight:600;font-size:13px;margin-bottom:8px;color:#333}"
        "figcaption small{font-weight:400;color:#777}"
        ".empty p{color:#999;font-style:italic;margin:16px 0}"
        "svg{width:100%;height:auto;display:block}"
        ".plot{fill:none;stroke:#eaeaea}"
        ".grid{stroke:#f0f0f0;stroke-width:1}"
        ".series{stroke:#2463eb;stroke-width:2}"
        ".axis{fill:#777;font-size:10px}"
        ".bar{fill:#2463eb}"
        ".bar-neg{fill:#c43d2f}"
        ".bar-label{fill:#222;font-size:11px}"
        ".bar-value{fill:#666;font-size:11px}"
        "table{width:100%;border-collapse:collapse;font-size:12px}"
        "th,td{text-align:left;padding:4px 8px;border-bottom:1px solid #eee}"
        "th{color:#555;font-weight:600}"
        "footer{margin-top:28px;color:#777;font-size:11px}"
    )

    manifest = {
        "generated_at": generated_at,
        "store_path": str(store_path),
        "view_row_counts": {name: len(rows) for name, rows in views.items()},
    }

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<title>IngredientGuard BI dashboard</title>'
        f'<style>{style}</style></head><body>'
        '<header>'
        '<h1>IngredientGuard BI dashboard</h1>'
        f'<p>Generated {html.escape(generated_at)} · source <code>{html.escape(str(store_path))}</code></p>'
        '</header>'
        f'<main class="grid">{charts}</main>'
        f'<footer>Manifest: <code>{html.escape(json.dumps(manifest, sort_keys=True))}</code></footer>'
        '</body></html>'
    )


# ------------------------------------------------------------------ entrypoint


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render a self-contained IngredientGuard BI dashboard.")
    parser.add_argument("--store", required=True, help="Path to telemetry.sqlite (read-only)")
    parser.add_argument("--out", required=True, help="Output HTML path")
    parser.add_argument(
        "--duckdb",
        action="store_true",
        help="Read the SQLite store via DuckDB's sqlite_scanner when available.",
    )
    args = parser.parse_args(argv)

    store_path = Path(args.store).resolve()
    if not store_path.exists():
        parser.error(f"store not found: {store_path}")

    views = load_views(store_path, use_duckdb=args.duckdb)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    html_doc = render_html(views, store_path=store_path, generated_at=now)
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    print(f"Wrote {out_path} ({sum(len(v) for v in views.values())} rows across {len(views)} views)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
