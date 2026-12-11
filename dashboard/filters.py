"""サイドバーのフィルタ（シグナル・リターン系列・ホライズン）の選択肢と適用。

Streamlit に依存しない。

フィルタは、選んだ metric のテーブルにその列があるときだけ出す。テーブルに列がなければ
そのテーブルには適用しない（例: ``quantile/cumulative`` に ``horizon`` 列はない）。
値の計算はせず、行を絞るだけ。
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import pandas as pd

SIGNAL = "signal"
RETURNS = "returns"
HORIZON = "horizon"
FILTER_COLUMNS = (SIGNAL, RETURNS, HORIZON)


@dataclass(frozen=True)
class Selection:
    """フィルタの選択。None はそのフィルタを適用しない。

    Attributes:
        signals: 表示するシグナル（複数）。
        returns: 表示するリターン系列（1つ）。
        horizon: 表示するホライズン（1つ）。
    """

    signals: tuple[str, ...] | None = None
    returns: str | None = None
    horizon: int | None = None


def filter_options(
    tables: Mapping[str, pd.DataFrame], ignore: Iterable[str] = ()
) -> dict[str, list]:
    """フィルタの列 -> 選択肢。

    シグナルとリターン系列はテーブルに現れた順（テーブル名順に走査）、ホライズンは昇順。
    どのテーブルにもない列と ``ignore`` の列は含めない。
    """
    ignored = set(ignore)
    out: dict[str, list] = {}
    for column in FILTER_COLUMNS:
        if column in ignored:
            continue
        values: list = []
        seen: set = set()
        for df in tables.values():
            if column not in df.columns:
                continue
            for v in df[column].dropna().unique().tolist():
                if v not in seen:
                    seen.add(v)
                    values.append(v)
        if values:
            out[column] = sorted(values) if column == HORIZON else values
    return out


def apply_filters(
    tables: Mapping[str, pd.DataFrame], selection: Selection
) -> dict[str, pd.DataFrame]:
    """各テーブルを選択で絞る。列のないテーブルには、そのフィルタを適用しない。"""
    return {name: _apply(df, selection) for name, df in tables.items()}


def _apply(df: pd.DataFrame, selection: Selection) -> pd.DataFrame:
    mask = pd.Series(True, index=df.index)
    if selection.signals is not None and SIGNAL in df.columns:
        mask &= df[SIGNAL].isin(list(selection.signals))
    if selection.returns is not None and RETURNS in df.columns:
        mask &= df[RETURNS] == selection.returns
    if selection.horizon is not None and HORIZON in df.columns:
        mask &= df[HORIZON] == selection.horizon
    return df if bool(mask.all()) else df[mask.to_numpy()]
