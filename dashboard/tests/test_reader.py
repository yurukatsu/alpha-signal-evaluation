import json
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from reader import (
    DEFAULT_CATEGORY_COLUMN,
    MetricEntry,
    RunNotFoundError,
    list_tables,
    load_consistent,
    load_metric,
    minutes_since,
    read_run_info,
    read_table,
    resolve_run_dir,
)


def _write_run_info(run_dir: Path, **overrides) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    info = {
        "created_at": "2026-01-01T09:00:00",
        "state": "finished",
        "pending": [],
        "ok": True,
        "status": [
            {"metric": "ic", "name": "ic", "status": "ok", "elapsed_sec": 0.1, "error": ""},
        ],
        "errors": {},
        "warnings": [],
        "notes": {},
        "config": {"output": {"formats": ["csv"]}, "metrics": [{"name": "ic", "params": {}}]},
    }
    info.update(overrides)
    (run_dir / "run_info.json").write_text(json.dumps(info), encoding="utf-8")


# --- resolve_run_dir ---------------------------------------------------------------------


def test_resolve_run_dir_accepts_output_dir_and_relative_path(tmp_path):
    _write_run_info(tmp_path / "out")
    assert resolve_run_dir(str(tmp_path / "out")) == (tmp_path / "out").resolve()
    assert resolve_run_dir("out", cwd=tmp_path) == (tmp_path / "out").resolve()


def test_resolve_run_dir_expands_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    _write_run_info(tmp_path / "out")
    assert resolve_run_dir("~/out") == (tmp_path / "out").resolve()


@pytest.mark.parametrize("text", ["", "   ", "missing"])
def test_resolve_run_dir_rejects_non_output_dir(tmp_path, text):
    # 出力ディレクトリの親（run_info.json がない）も受け付けない（配下は走査しない）
    _write_run_info(tmp_path / "parent" / "out")
    with pytest.raises(RunNotFoundError):
        resolve_run_dir(text, cwd=tmp_path)
    with pytest.raises(RunNotFoundError):
        resolve_run_dir(str(tmp_path / "parent"))


# --- read_run_info -----------------------------------------------------------------------


def test_only_ok_metrics_are_shown_and_params_follow_id(tmp_path):
    _write_run_info(
        tmp_path,
        state="running",
        pending=["autocorr"],
        status=[
            {"metric": "ic", "name": "ic", "status": "ok", "error": ""},
            {"metric": "q10", "name": "quantile", "status": "ok", "error": ""},
            {"metric": "category_ic", "name": "category_ic", "status": "failed", "error": "E"},
        ],
        errors={"category_ic": "Traceback ...\nE"},
        notes={"ic": ["note"]},
        config={
            "output": {"formats": ["csv"]},
            "metrics": [
                {"name": "ic", "id": None, "params": {}},
                {"name": "quantile", "id": "q10", "params": {"n_quantiles": 10}},
                {"name": "category_ic", "params": {"column": "sector"}},
                {"name": "autocorr", "params": {}},
            ],
        },
    )
    info = read_run_info(tmp_path)
    assert [m.key for m in info.metrics] == ["ic", "q10"]  # failed / pending は出さない
    q10 = info.metric("q10")
    assert q10.name == "quantile" and q10.params == {"n_quantiles": 10}
    assert info.metric("ic").notes == ("note",)
    assert info.metric("category_ic") is None
    assert [r["metric"] for r in info.failed] == ["category_ic"]
    assert info.pending == ("autocorr",)


def test_old_run_info_without_state(tmp_path):
    # state / pending が入る前の形式（examples/global/output など）
    _write_run_info(tmp_path)
    raw = json.loads((tmp_path / "run_info.json").read_text())
    del raw["state"], raw["pending"]
    (tmp_path / "run_info.json").write_text(json.dumps(raw))
    info = read_run_info(tmp_path)
    assert info.state is None and info.pending == ()
    assert [m.key for m in info.metrics] == ["ic"]


def test_category_column_from_params():
    assert MetricEntry("c", "category_ic").category_column == DEFAULT_CATEGORY_COLUMN
    assert MetricEntry("c", "category_ic", {"column": "sector"}).category_column == "sector"


# --- 形式の選択 ---------------------------------------------------------------------------


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"date": ["20240131"], "ic": [0.1], "signal": ["a"]})


def test_stale_format_from_previous_run_is_not_read(tmp_path):
    # 前回は parquet、今回は csv だけ → 前回の parquet を読まない
    (tmp_path / "ic").mkdir()
    _frame().to_parquet(tmp_path / "ic" / "timeseries.parquet")
    _frame().to_csv(tmp_path / "ic" / "timeseries.csv", index=False)
    assert list_tables(tmp_path, "ic", ("csv",)) == {
        "timeseries": tmp_path / "ic" / "timeseries.csv"
    }
    assert list_tables(tmp_path, "ic", ("parquet", "csv")) == {
        "timeseries": tmp_path / "ic" / "timeseries.parquet"
    }


def test_formats_default_to_both_when_not_recorded(tmp_path):
    _write_run_info(tmp_path, config=None)
    assert read_run_info(tmp_path).formats == ("parquet", "csv")
    _write_run_info(tmp_path, config={"output": {"formats": ["csv", "parquet", "xlsx"]}})
    assert read_run_info(tmp_path).formats == ("parquet", "csv")


def test_tmp_files_are_ignored(tmp_path):
    (tmp_path / "ic").mkdir()
    _frame().to_csv(tmp_path / "ic" / ".tmp-timeseries.csv", index=False)
    _frame().to_csv(tmp_path / "ic" / "summary.csv", index=False)
    assert list(list_tables(tmp_path, "ic", ("csv",))) == ["summary"]
    assert list_tables(tmp_path, "missing", ("csv",)) == {}


# --- read_table --------------------------------------------------------------------------


def test_csv_keys_stay_strings_and_ints_are_ints(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(
        "date,signal,returns,horizon,sector,ic\n"
        "200801,001,total,1,05,0.1\n"
        "200802,001,total,3,05,\n",
        encoding="utf-8-sig",
    )
    df = read_table(path, "sector")
    assert df["date"].tolist() == ["200801", "200802"]
    assert df["signal"].tolist() == ["001", "001"]
    assert df["sector"].tolist() == ["05", "05"]
    assert df["horizon"].dtype == "int64"
    assert pd.isna(df["ic"].iloc[1])  # 欠損は欠損のまま
    assert list(df.columns)[0] == "date"  # BOM が列名に残らない


def test_csv_with_index_is_restored(tmp_path):
    matrix = pd.DataFrame([[1.0, 0.2], [0.2, 1.0]], index=["a", "b"], columns=["a", "b"])
    path = tmp_path / "matrix.csv"
    matrix.to_csv(path, encoding="utf-8-sig")
    df = read_table(path)
    assert df.index.tolist() == ["a", "b"] and df.columns.tolist() == ["a", "b"]


def test_empty_csv_is_empty_frame(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("\n", encoding="utf-8-sig")
    assert read_table(path).empty


def test_broken_table_is_isolated(tmp_path):
    (tmp_path / "ic").mkdir()
    (tmp_path / "ic" / "bad.parquet").write_bytes(b"not parquet")
    _frame().to_parquet(tmp_path / "ic" / "good.parquet")
    result = load_metric(tmp_path, MetricEntry("ic", "ic"), ("parquet",))
    assert list(result.tables) == ["good"]
    assert list(result.errors) == ["bad"]


# --- 書き込み中の run_info.json ------------------------------------------------------------


def _touch(path: Path, ns: int) -> None:
    os.utime(path, ns=(ns, ns))


def test_load_consistent_retries_once_when_run_info_changes(tmp_path):
    _write_run_info(tmp_path)
    path = tmp_path / "run_info.json"
    _touch(path, 1_000_000_000)
    calls = []

    def load(info):
        calls.append(info.state)
        if len(calls) == 1:  # 1回目の読み込み中に書き換わる
            _write_run_info(tmp_path, state="running", pending=["x"])
            _touch(path, 2_000_000_000)
        return len(calls)

    info, result, stable = load_consistent(tmp_path, load)
    assert stable and result == 2 and info.state == "running"


def test_load_consistent_reports_unstable_when_always_changing(tmp_path):
    _write_run_info(tmp_path)
    path = tmp_path / "run_info.json"
    counter = iter(range(1, 100))

    def load(info):
        _touch(path, next(counter) * 1_000_000_000)
        return None

    _, _, stable = load_consistent(tmp_path, load)
    assert not stable


def test_minutes_since():
    now = datetime.fromisoformat("2026-01-01T10:30:00").timestamp()  # ローカル時刻
    assert minutes_since("2026-01-01T10:00:00", now=now) == pytest.approx(30)
    assert minutes_since(None) is None
    assert minutes_since("not a date") is None


# --- レビューで見つかった読み込みの不具合の回帰テスト ----------------------------------------


def test_csv_keeps_na_like_strings_as_values(tmp_path):
    # "NA"（北米の地域コード等）や "None" は値。欠損は空欄だけ
    path = tmp_path / "t.csv"
    path.write_text(
        "signal,returns,category,mean_ic\nNA,total,None,0.1\nb,total,NA,\n", encoding="utf-8-sig"
    )
    df = read_table(path)
    assert df["signal"].tolist() == ["NA", "b"]
    assert df["category"].tolist() == ["None", "NA"]
    assert pd.isna(df["mean_ic"].iloc[1])


def test_int_columns_are_converted_only_when_integral(tmp_path):
    frame = pd.DataFrame({"quantile": [0.25, 0.5], "horizon": ["1M", "3M"], "v": [1.0, 2.0]})
    frame.to_csv(tmp_path / "t.csv", index=False, encoding="utf-8-sig")
    frame.to_parquet(tmp_path / "t.parquet")
    for name in ("t.csv", "t.parquet"):
        df = read_table(tmp_path / name)
        assert df["quantile"].tolist() == [0.25, 0.5], name  # 切り捨てない
        assert df["horizon"].tolist() == ["1M", "3M"], name  # 例外にしない


def test_csv_index_keeps_numeric_looking_names(tmp_path):
    matrix = pd.DataFrame([[1.0, 0.2], [0.2, 1.0]], index=["001", "010"], columns=["001", "010"])
    matrix.to_csv(tmp_path / "matrix.csv", encoding="utf-8-sig")
    df = read_table(tmp_path / "matrix.csv")
    assert df.index.tolist() == ["001", "010"]


def test_parquet_dimension_columns_become_strings(tmp_path):
    # 業種コードが整数のままの分類でも、csv と同じく文字列のカテゴリとして扱う
    frame = pd.DataFrame({"category": [3050, 9050], "signal": ["a", "a"], "mean_ic": [0.1, np.nan]})
    frame.to_parquet(tmp_path / "t.parquet")
    df = read_table(tmp_path / "t.parquet")
    assert df["category"].tolist() == ["3050", "9050"]
    with_missing = pd.DataFrame({"category": [3050.0, np.nan]})
    with_missing.to_parquet(tmp_path / "m.parquet")
    values = read_table(tmp_path / "m.parquet")["category"]
    assert values.iloc[0] == "3050" and pd.isna(values.iloc[1])
