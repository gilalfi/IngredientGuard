from pathlib import Path

import pytest

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.scoring import HealthProfile
from ingredientguard.store import DatasetStore

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "data" / "samples"
PRODUCTS = SAMPLES / "products"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def store() -> DatasetStore:
    return DatasetStore.load(SAMPLES)


@pytest.fixture
def analyze(store):
    def run(text: str, **kwargs):
        profile = kwargs.pop("profile", None)
        options = AnalysisOptions.for_dataset(
            SAMPLES, profile=HealthProfile.from_dict(profile), **kwargs
        )
        return analyze_text(text, store, options)

    return run
