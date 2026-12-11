"""`alpha-eval run` の出力ディレクトリを可視化する Streamlit アプリ。

起動（リポジトリのルートで）::

    uv run --group app streamlit run dashboard/app.py
    uv run --group app streamlit run dashboard/app.py -- examples/japan/output   # パスの初期値

仕様は README.md を参照。このファイルは画面の組み立てだけを行い、読み込みは ``reader``、
フィルタは ``filters``、グラフは ``views`` に任せる。
"""

import json
import sys
from pathlib import Path
from types import ModuleType

import pandas as pd
import streamlit as st
import views
from filters import HORIZON, RETURNS, SIGNAL, Selection, apply_filters, filter_options
from reader import (
    MetricEntry,
    MetricTables,
    RunInfo,
    RunNotFoundError,
    load_consistent,
    load_metric,
    minutes_since,
    read_run_info,
    read_table,
    resolve_run_dir,
    signature,
)

STATE_LABELS = {
    "finished": "完了（finished）",
    "running": "実行中（running）",
    "aborted": "中断（aborted）",
}

# サイドバーのフィルタの session_state のキー（パス・metric を切り替えても選択を引き継ぎ、
# 選択肢にない値だけを外す）
FILTER_KEYS = {SIGNAL: "filter_signal", RETURNS: "filter_returns", HORIZON: "filter_horizon"}
METRIC_KEY = "metric"
PICK_SIGNAL_KEY = "pick_signal"

# 選択を引き継ぐ widget のキー。Streamlit はその実行で描かなかった widget の state を消すので
# （例: signal 列のない metric を挟むとシグナルの選択が消える）、毎回書き戻して残す
PERSISTED_KEYS = (*FILTER_KEYS.values(), METRIC_KEY, PICK_SIGNAL_KEY)


@st.cache_data(max_entries=256, show_spinner=False)
def _read_cached(path: str, sig: tuple[int, int], category_column: str) -> pd.DataFrame:
    """テーブルの読み込みのキャッシュ。キーは (パス, (更新時刻, サイズ), カテゴリの列名)。"""
    del sig  # キャッシュのキーにだけ使う
    return read_table(Path(path), category_column)


def cached_reader(path: Path, category_column: str) -> pd.DataFrame:
    return _read_cached(str(path), signature(path), category_column)


@st.cache_resource
def _views() -> dict[str, ModuleType]:
    return views.discover()


def main() -> None:
    st.set_page_config(page_title="alpha-eval dashboard", layout="wide")
    for k in PERSISTED_KEYS:
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]
    st.sidebar.title("alpha-eval dashboard")

    default = sys.argv[1] if len(sys.argv) > 1 else ""
    text = st.sidebar.text_input(
        "出力ディレクトリ",
        value=default,
        key="path",
        help="`alpha-eval run` の出力ディレクトリ（run_info.json のあるディレクトリ）",
    )
    if st.sidebar.button("再読み込み"):
        st.cache_data.clear()

    if not text.strip():
        st.info("サイドバーに出力ディレクトリのパスを入力してください。")
        return
    try:
        run_dir = resolve_run_dir(text)
    except RunNotFoundError as e:
        st.error(
            f"{e}\n\n`alpha-eval run` の出力ディレクトリ（run_info.json のあるディレクトリ）を"
            "指定してください。"
        )
        return
    try:
        first = read_run_info(run_dir)
    except (OSError, ValueError) as e:
        st.error(f"run_info.json を読めません: {e}")
        return

    state_box = st.sidebar.container()
    if not first.formats:
        render_state(state_box, first)
        render_banner(first, stable=True)
        st.warning(
            "この run は csv / parquet で書き出されていないため表示できません"
            "（report.xlsx は読みません）。config の `output.formats` に parquet か csv を加えて"
            "再実行してください。"
        )
        return
    entries = first.metrics
    if not entries:
        render_state(state_box, first)
        render_banner(first, stable=True)
        st.warning("表示できる metric がありません（status が ok の metric がない）。")
        return

    labels = {e.key: _label(e) for e in entries}
    # key を付けて、実行中の run で metric が増えても（選択肢が変わっても）選択を保つ
    _keep_valid_single(METRIC_KEY, list(labels))
    key = st.sidebar.selectbox(
        "metric", list(labels), format_func=labels.__getitem__, key=METRIC_KEY
    )

    def load(info: RunInfo) -> tuple[MetricEntry, MetricTables] | None:
        entry = info.metric(key)
        if entry is None:
            return None
        return entry, load_metric(run_dir, entry, info.formats, cached_reader)

    try:
        info, loaded, stable = load_consistent(run_dir, load)
    except (OSError, ValueError) as e:
        st.error(f"run_info.json を読めません: {e}")
        return
    render_state(state_box, info)
    render_banner(info, stable)
    if loaded is None:
        st.warning(f"{key} は読み込みの間に表示できない状態になりました。再読み込みしてください。")
        return
    entry, data = loaded
    module = _views().get(entry.name)
    selection = sidebar_filters(data.tables, views.ignored_filters(module))
    filtered = apply_filters(data.tables, selection)
    signal = sidebar_signal_picker(filtered, views.signal_picker_table(module))
    render_metric(entry, data, filtered, module, selection, signal)


def _label(entry: MetricEntry) -> str:
    return entry.key if entry.key == entry.name else f"{entry.key}（{entry.name}）"


def render_state(box, info: RunInfo) -> None:
    """サイドバーの run の状態。"""
    if info.state is None:
        box.markdown("**状態**: 不明（古い形式の run_info.json）")
    else:
        box.markdown(f"**状態**: {STATE_LABELS.get(info.state, info.state)}")
    if info.created_at:
        box.caption(f"最終更新: {info.created_at}")


def render_banner(info: RunInfo, stable: bool) -> None:
    """メイン領域の上の、run の状態・失敗・警告。"""
    pending = "、".join(info.pending) or "なし"
    if info.state == "running":
        elapsed = minutes_since(info.created_at)
        since = f"（最終更新から {elapsed:.0f} 分）" if elapsed is not None else ""
        st.warning(
            "実行中、または強制終了で止まった run です"
            f"{since}。表示しているのは書き出し済みの metric だけです。未完了: {pending}"
        )
    elif info.state == "aborted":
        st.warning(
            f"中断した run です。表示しているのは書き出し済みの metric だけです。未完了: {pending}"
        )
    if not stable:
        st.warning("読み込み中に run_info.json が書き換わりました。再読み込みしてください。")
    for record in info.failed:
        key = str(record.get("metric"))
        st.error(f"{key} は失敗しました: {record.get('error') or '(エラーメッセージなし)'}")
        traceback = info.errors.get(key)
        if traceback:
            with st.expander(f"{key} のトレースバック"):
                st.code(traceback, language="text")
    if info.warnings:
        with st.expander(f"警告（{len(info.warnings)} 件）"):
            for w in info.warnings:
                st.markdown(f"- {w}")


def sidebar_filters(tables: dict[str, pd.DataFrame], ignore: frozenset[str]) -> Selection:
    """サイドバーのフィルタ。テーブルに列があるものだけを出す。"""
    options = filter_options(tables, ignore)
    signals = returns = horizon = None
    if SIGNAL in options:
        key = FILTER_KEYS[SIGNAL]
        _keep_valid_multi(key, options[SIGNAL])
        signals = tuple(st.sidebar.multiselect("シグナル", options[SIGNAL], key=key))
    if RETURNS in options:
        key = FILTER_KEYS[RETURNS]
        _keep_valid_single(key, options[RETURNS])
        returns = st.sidebar.selectbox("リターン系列", options[RETURNS], key=key)
    if HORIZON in options:
        key = FILTER_KEYS[HORIZON]
        _keep_valid_single(key, options[HORIZON])
        horizon = st.sidebar.selectbox("ホライズン", options[HORIZON], key=key)
    return Selection(signals=signals, returns=returns, horizon=horizon)


def sidebar_signal_picker(tables: dict[str, pd.DataFrame], table: str | None) -> str | None:
    """グラフに描くシグナルを1つ選ぶ欄（ビューが ``PICK_SIGNAL_FROM`` を持つときだけ）。"""
    df = tables.get(table) if table else None
    if df is None or SIGNAL not in df.columns:
        return None
    options = df[SIGNAL].dropna().unique().tolist()
    if not options:
        return None
    _keep_valid_single(PICK_SIGNAL_KEY, options)
    return st.sidebar.selectbox("グラフに描くシグナル（1つ）", options, key=PICK_SIGNAL_KEY)


def _keep_valid_multi(key: str, options: list) -> None:
    """選択肢にない値を外す。

    初回、前回が全選択だった場合（絞り込んでいない）、全部外れた場合は、新しい選択肢の全部にする。
    """
    options_key = f"{key}::options"  # widget ではないキーなので、Streamlit に消されない
    current = st.session_state.get(key)
    previous_options = st.session_state.get(options_key)
    st.session_state[options_key] = list(options)
    if not current or (previous_options is not None and set(current) >= set(previous_options)):
        st.session_state[key] = list(options)
        return
    kept = [v for v in current if v in options]
    st.session_state[key] = kept or list(options)


def _keep_valid_single(key: str, options: list) -> None:
    """選択肢にない値なら先頭にする。"""
    if st.session_state.get(key) not in options:
        st.session_state[key] = options[0]


def render_metric(
    entry: MetricEntry,
    data: MetricTables,
    filtered: dict[str, pd.DataFrame],
    module: ModuleType | None,
    selection: Selection,
    signal: str | None,
) -> None:
    """選んだ metric のグラフと表。"""
    st.header(_label(entry))
    if entry.params:
        st.caption("params: " + ", ".join(f"{k} = {_format(v)}" for k, v in entry.params.items()))
    for note in entry.notes:
        st.caption(f"注記: {note}")
    for table, error in data.errors.items():
        st.error(f"{table} を読み込めませんでした: {error}")
    if not data.tables:
        st.info("テーブルがありません。")
        return

    if module is None:
        st.caption("専用ビューのない metric のため、表だけを表示します。")
    else:
        ctx = views.ViewContext(
            params=entry.params,
            category_column=entry.category_column,
            horizon=selection.horizon,
            signal=signal,
        )
        try:
            charts = module.render(filtered, ctx)
        except Exception as e:  # noqa: BLE001 - ビューの失敗で表まで消さない
            st.error(f"グラフを描けませんでした: {type(e).__name__}: {e}")
            charts = []
        else:
            if not charts:
                st.info("グラフにできるデータがありません（フィルタを確認してください）。")
        for i, chart in enumerate(charts):
            st.subheader(chart.title)
            # key がないと、内容が同じグラフが2つあるときに要素 ID が重複して落ちる
            st.plotly_chart(chart.figure, width="stretch", key=f"chart::{entry.key}::{i}")
            if chart.caption:
                st.caption(chart.caption)

    st.subheader("表")
    main = views.main_tables(module)
    for name, df in filtered.items():
        has_index = not isinstance(data.tables[name].index, pd.RangeIndex)
        with st.expander(f"{name}（{len(df):,} 行）", expanded=not main or name in main):
            if df.empty:
                st.info("データなし")
                continue
            st.dataframe(df, hide_index=not has_index)
            st.download_button(
                "CSV をダウンロード",
                df.to_csv(index=has_index).encode("utf-8-sig"),
                file_name=f"{entry.key}_{name}.csv",
                mime="text/csv",
                key=f"download::{entry.key}::{name}",
            )


def _format(value) -> str:
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)


main()
