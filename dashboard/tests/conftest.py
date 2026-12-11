"""dashboard のテストの共通部分。

``dashboard/`` を import パスに足す（app.py を ``streamlit run`` したときと同じく、
``reader`` / ``filters`` / ``views`` をトップレベルのモジュールとして読む）。
"""

import sys
from pathlib import Path

import pytest

DASHBOARD_DIR = Path(__file__).resolve().parents[1]
if str(DASHBOARD_DIR) not in sys.path:
    sys.path.insert(0, str(DASHBOARD_DIR))

APP = DASHBOARD_DIR / "app.py"

BUILTIN_METRICS = (
    "ic",
    "quantile",
    "category_ic",
    "category_quantile",
    "category_returns",
    "alpha_decay",
    "autocorr",
    "factor_correlation",
)


def write_run(directory: Path, formats: list[str], metrics: list[dict] | None = None) -> Path:
    """本体の ``evaluate()`` で合成データを評価し、``directory`` に書き出す。

    出力形式の仕様（README.md の §7）に追従できているかを確かめるため、このヘルパーに限り
    本体のパッケージを import する。
    """
    from alpha_signal_evaluation import evaluate
    from alpha_signal_evaluation.testing import make_synthetic_bundle

    if metrics is None:
        metrics = [{"name": n} for n in BUILTIN_METRICS]
        metrics.append({"name": "quantile", "id": "q10", "params": {"n_quantiles": 10}})
    config = {
        "version": 1,
        "metrics": metrics,
        "output": {"dir": str(directory), "formats": formats},
    }
    report = evaluate(config, data=make_synthetic_bundle(), save=True, n_jobs=1)
    assert not report.errors, report.errors
    return directory


@pytest.fixture(scope="session")
def csv_run(tmp_path_factory) -> Path:
    return write_run(tmp_path_factory.mktemp("csv_run"), ["csv"])


@pytest.fixture(scope="session")
def parquet_run(tmp_path_factory) -> Path:
    return write_run(tmp_path_factory.mktemp("parquet_run"), ["parquet"])
