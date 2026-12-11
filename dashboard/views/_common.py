"""専用ビューの共通部分（型と描画のヘルパー）。

描画の規則は README.md の §5.1 を参照。要点:

- 欠損は途切れとして描く（plotly の既定 ``connectgaps=False``。fillna / dropna をしない）。
- 文字列の日付キーは軸の表示にだけ日付型に変換する。日付はずらさない。
- 値は生の数値のまま描く（% 表示にしない）。新しい統計量を計算しない。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

DATE = "date"
SIGNAL = "signal"
PORTFOLIO = "portfolio"


@dataclass(frozen=True)
class ViewContext:
    """ビューに渡す、テーブル以外の情報。

    Attributes:
        params: config に書かれた params（既定値は補われていない）。
        category_column: カテゴリの列名（``params.column``、なければ ``category``）。
        horizon: サイドバーで選んだホライズン（フィルタがなければ None）。
        signal: サイドバーで1つ選んだシグナル（モジュールが ``PICK_SIGNAL_FROM`` を持つときだけ。
            なければ None）。
    """

    params: Mapping[str, Any] = field(default_factory=dict)
    category_column: str = "category"
    horizon: int | None = None
    signal: str | None = None


@dataclass(frozen=True)
class Chart:
    """ビューが返すグラフ1つ。

    Attributes:
        title: 見出し。
        figure: plotly の Figure。
        caption: グラフの下に出す注記。
    """

    title: str
    figure: go.Figure
    caption: str | None = None


def nonempty(tables: Mapping[str, pd.DataFrame], name: str, *columns: str) -> pd.DataFrame | None:
    """テーブルが存在し、行があり、``columns`` をすべて持つなら返す。それ以外は None。"""
    df = tables.get(name)
    if df is None or df.empty or not set(columns) <= set(df.columns):
        return None
    return df


def date_axis(values: pd.Series) -> pd.Series:
    """日付キー（8 桁 = yyyymmdd、6 桁 = yyyymm）を軸の表示用に日付型にする。

    形式が揃っていなければ文字列のまま返す（カテゴリの軸になる）。
    """
    text = values.astype(str)
    for length, fmt in ((8, "%Y%m%d"), (6, "%Y%m")):
        if text.str.fullmatch(rf"\d{{{length}}}").all():
            return pd.to_datetime(text, format=fmt)
    return text


def line_over_dates(
    df: pd.DataFrame, y: str, color: str | None, title: str | None = None
) -> go.Figure:
    """x = 日付の折れ線。欠損は途切れになる（行を落とさない）。"""
    data = df.sort_values(DATE, kind="stable").copy()
    data["_x"] = date_axis(data[DATE])
    fig = px.line(
        data,
        x="_x",
        y=y,
        color=color,
        category_orders=_orders(data, color),
        title=title,
        labels={"_x": "date"},
    )
    return _style(fig)


def line_over_ints(df: pd.DataFrame, x: str, y: str, color: str | None) -> go.Figure:
    """x = 整数の次元（horizon / lag）の点付き折れ線。"""
    data = df.sort_values(x, kind="stable")
    fig = px.line(data, x=x, y=y, color=color, markers=True, category_orders=_orders(data, color))
    fig.update_xaxes(tickmode="array", tickvals=sorted(data[x].dropna().unique().tolist()))
    return _style(fig)


def grouped_bar(df: pd.DataFrame, x: str, y: str, color: str | None) -> go.Figure:
    """x = カテゴリの棒（色ごとに並べる）。x の並びは現れた順。"""
    fig = px.bar(
        df,
        x=x,
        y=y,
        color=color,
        barmode="group",
        category_orders={**_orders(df, x), **_orders(df, color)},
    )
    fig.update_xaxes(type="category")  # 数値に見えるカテゴリ（業種コード等）も等間隔に並べる
    return _style(fig)


def heatmap(matrix: pd.DataFrame, title: str | None = None) -> go.Figure:
    """行列のヒートマップ（0 を中心にした発散型の色。値を表示する）。"""
    values = matrix.astype(float)
    limit = float(values.abs().max().max()) if values.notna().any().any() else 1.0
    fig = px.imshow(
        values,
        text_auto=".2f",
        color_continuous_scale="RdBu_r",
        zmin=-limit or -1.0,
        zmax=limit or 1.0,
        aspect="auto",
        title=title,
    )
    fig.update_xaxes(type="category")
    fig.update_yaxes(type="category")
    return _style(fig)


def pivot_unique(df: pd.DataFrame, index: str, columns: str, values: str) -> pd.DataFrame | None:
    """並べ替えだけの pivot。(index, columns) が重複する（集計が必要になる）なら None。"""
    if df.duplicated([index, columns]).any():
        return None
    out = df.pivot(index=index, columns=columns, values=values)
    out = out.reindex(index=_unique(df[index]), columns=_unique(df[columns]))
    out.index.name = index
    out.columns.name = columns
    return out


def _unique(values: pd.Series) -> list:
    return list(dict.fromkeys(values.dropna().tolist()))


def _orders(df: pd.DataFrame, column: str | None) -> dict[str, Sequence]:
    if column is None or column not in df.columns:
        return {}
    return {column: _unique(df[column])}


def _style(fig: go.Figure) -> go.Figure:
    fig.update_layout(margin={"l": 10, "r": 10, "t": 40, "b": 10}, legend_title_text="")
    return fig
