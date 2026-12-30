"""Guard against accidental region regressions in web/api/fly.toml.
`fra` was chosen in Sprint 3 to put the API ~60 ms closer to Israel
vs the previous `iad` deployment."""
from __future__ import annotations

from pathlib import Path

FLY_TOML = Path(__file__).resolve().parents[2] / "web" / "api" / "fly.toml"


def _parse_primary_region(path: Path) -> str:
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("#"):
            continue
        if line.startswith("primary_region"):
            # `primary_region = "fra"` or variants with whitespace
            _, _, rhs = line.partition("=")
            rhs = rhs.strip().split("#", 1)[0].strip()
            return rhs.strip('"').strip("'")
    raise AssertionError("primary_region not found in fly.toml")


def test_primary_region_is_fra():
    assert _parse_primary_region(FLY_TOML) == "fra"


def test_fly_toml_still_declares_the_api_app():
    text = FLY_TOML.read_text(encoding="utf-8")
    assert 'app = "ingredientguard-api"' in text
    # http_service health check still points at /healthz so the region
    # change didn't accidentally break the probe path.
    assert "path = \"/healthz\"" in text
