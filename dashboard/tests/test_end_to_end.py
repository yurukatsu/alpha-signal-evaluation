"""本体の ``evaluate()`` の実際の出力を読んで描けることを確かめる（README.md の §7）。

本体の出力形式（ファイル配置・run_info.json・テーブルの列）を変えてこのテストが落ちたら、
``reader.py`` / ``views/`` / README.md を合わせて直す。
"""

import sys

import pandas as pd
import pytest
import views
from conftest import APP, BUILTIN_METRICS, write_run
from filters import HORIZON, RETURNS, SIGNAL, Selection, apply_filters, filter_options
from reader import load_metric, read_run_info, resolve_run_dir
from views._common import ViewContext


def _first(options: dict, column: str):
    return options[column][0] if column in options else None


@pytest.mark.parametrize("run", ["csv_run", "parquet_run"])
def test_every_builtin_view_draws_from_real_output(run, request):
    run_dir = resolve_run_dir(str(request.getfixturevalue(run)))
    info = read_run_info(run_dir)
    assert info.state == "finished"
    found = views.discover()
    entries = info.metrics
    assert {e.name for e in entries} == set(BUILTIN_METRICS)

    for entry in entries:
        data = load_metric(run_dir, entry, info.formats)
        assert not data.errors, (entry.key, data.errors)
        assert data.tables, entry.key
        module = found[entry.name]
        options = filter_options(data.tables, views.ignored_filters(module))
        selection = Selection(
            signals=tuple(options[SIGNAL]) if SIGNAL in options else None,
            returns=_first(options, RETURNS),
            horizon=_first(options, HORIZON),
        )
        ctx = ViewContext(entry.params, entry.category_column, selection.horizon)
        charts = module.render(apply_filters(data.tables, selection), ctx)
        assert charts, entry.key
        for table in views.main_tables(module):
            assert table in data.tables, (entry.key, table)


def test_csv_and_parquet_read_the_same(csv_run, parquet_run):
    csv_info, pq_info = read_run_info(csv_run), read_run_info(parquet_run)
    for entry in csv_info.metrics:
        from_csv = load_metric(csv_run, entry, csv_info.formats).tables
        from_pq = load_metric(parquet_run, pq_info.metric(entry.key), pq_info.formats).tables
        assert from_csv.keys() == from_pq.keys()
        for name in from_csv:
            a, b = from_csv[name], from_pq[name]
            assert list(a.columns) == list(b.columns), (entry.key, name)
            if "date" in a.columns:
                assert a["date"].map(type).eq(str).all() and b["date"].map(type).eq(str).all()
            pd.testing.assert_frame_equal(
                a.reset_index(drop=isinstance(a.index, pd.RangeIndex)),
                b.reset_index(drop=isinstance(b.index, pd.RangeIndex)),
                check_dtype=False,
                check_index_type=False,
                check_column_type=False,
            )


def test_rerun_with_fewer_metrics_hides_leftovers(tmp_path):
    # 前回の実行のディレクトリ（今回の config にない metric）が残っていても出さない
    write_run(tmp_path, ["parquet"])
    write_run(tmp_path, ["csv"], metrics=[{"name": "ic"}])
    info = read_run_info(tmp_path)
    assert [m.key for m in info.metrics] == ["ic"]
    assert (tmp_path / "quantile").is_dir()  # 残骸はある
    tables = load_metric(tmp_path, info.metric("ic"), info.formats).tables
    assert set(tables) == {"summary", "timeseries"}
    assert all(isinstance(df, pd.DataFrame) for df in tables.values())


# --- app.py のスモークテスト ---------------------------------------------------------------


def test_app_renders_every_metric(csv_run, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(sys, "argv", [str(APP)])
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    assert not at.exception
    assert at.info  # パスの入力を促す

    at.text_input(key="path").input(str(csv_run)).run()
    assert not at.exception
    metric_box = at.sidebar.selectbox[0]
    keys = list(metric_box.options)
    assert "q10（quantile）" in keys
    for label in keys:
        at.sidebar.selectbox[0].select(label).run()
        assert not at.exception, label
        assert not at.error, (label, [e.value for e in at.error])


def test_app_shows_error_for_non_output_dir(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(sys, "argv", [str(APP), str(tmp_path)])
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    assert not at.exception
    assert at.error and "run_info.json" in at.error[0].value
