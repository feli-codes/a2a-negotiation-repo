import json
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def weights_path(repo_root: Path) -> Path:
    return repo_root / "config" / "weights.json"


@pytest.fixture(scope="session")
def benchmark_scenarios(repo_root: Path) -> list[dict]:
    return json.loads((repo_root / "data" / "benchmark.json").read_text())


@pytest.fixture(scope="session")
def sample_scenario(benchmark_scenarios: list[dict]) -> dict:
    return benchmark_scenarios[0]
