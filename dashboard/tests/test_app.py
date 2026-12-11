"""app.py の画面の状態（widget の選択の引き継ぎ・実行中の run・表示できない run）のテスト。"""

import json
import sys

import pytest
from conftest import APP, write_run


@pytest.fixture
def open_app(monkeypatch):
    from streamlit.testing.v1 import AppTest

    def _open(path):
        monkeypatch.setattr(sys, "argv", [str(APP), str(path)])
        at = AppTest.from_file(str(APP), default_timeout=60)
        at.run()
        assert not at.exception
        return at

    return _open


def _select_metric(at, key):
    at.selectbox(key="metric").select(key).run()
    assert not at.exception and not at.error, [e.value for e in at.error]


def test_filters_survive_metrics_without_those_filters(csv_run, open_app):
    at = open_app(csv_run)
    _select_metric(at, "ic")
    at.multiselect(key="filter_signal").set_value(["noise"]).run()
    at.selectbox(key="filter_returns").select("specific").run()
    at.selectbox(key="filter_horizon").select(3).run()

    _select_metric(at, "category_returns")  # signal 列がない
    _select_metric(at, "alpha_decay")  # horizon のフィルタを出さない
    _select_metric(at, "factor_correlation")  # フィルタがない
    _select_metric(at, "ic")
    assert at.multiselect(key="filter_signal").value == ["noise"]
    assert at.selectbox(key="filter_returns").value == "specific"
    assert at.selectbox(key="filter_horizon").value == 3
    assert any("h = 3" in s.value for s in at.subheader)


def test_unfiltered_signals_include_new_options(tmp_path, open_app):
    # 絞り込んでいない（全選択）なら、切り替え先にしかないシグナルも表示する
    run = write_run(
        tmp_path,
        ["csv"],
        metrics=[
            {"name": "ic", "params": {"signals": ["alpha", "noise"]}},
            {"name": "quantile"},
        ],
    )
    at = open_app(run)
    _select_metric(at, "ic")
    assert at.multiselect(key="filter_signal").value == ["alpha", "noise"]
    _select_metric(at, "quantile")
    assert at.multiselect(key="filter_signal").value == ["alpha", "noise", "mixed"]


def test_metric_selection_survives_new_metrics_in_running_run(tmp_path, open_app):
    run = write_run(tmp_path, ["csv"])
    path = run / "run_info.json"
    info = json.loads(path.read_text(encoding="utf-8"))
    finished = dict(info)
    info.update(state="running", status=info["status"][:-1], pending=[info["status"][-1]["metric"]])
    path.write_text(json.dumps(info), encoding="utf-8")

    at = open_app(run)
    assert any("未完了" in w.value for w in at.warning)
    _select_metric(at, "category_returns")
    path.write_text(json.dumps(finished), encoding="utf-8")  # 残りの metric が書き終わった
    at.sidebar.button[0].click().run()  # 再読み込み
    assert not at.exception
    assert at.selectbox(key="metric").value == "category_returns"
    assert not any("未完了" in w.value for w in at.warning)


def test_cumulative_signal_is_picked_in_sidebar(csv_run, open_app):
    at = open_app(csv_run)
    _select_metric(at, "quantile")
    picker = at.selectbox(key="pick_signal")
    assert picker.options == ["alpha", "noise", "mixed"]
    picker.select("mixed").run()
    titles = [s.value for s in at.subheader]
    assert [t for t in titles if t.startswith("累積リターン")] == ["累積リターン: mixed（h = 1）"]


def test_xlsx_only_run_explains_why_nothing_is_shown(tmp_path, open_app):
    run = write_run(tmp_path, ["xlsx"], metrics=[{"name": "ic"}])
    at = open_app(run)
    assert any("csv / parquet で書き出されていない" in w.value for w in at.warning)
    assert not at.info
