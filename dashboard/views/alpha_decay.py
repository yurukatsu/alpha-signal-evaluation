"""``alpha_decay``: x = ホライズンの mean_ic と spread_per_period の折れ線。"""

from ._common import SIGNAL, Chart, ViewContext, line_over_ints, nonempty

TABLES = ("decay",)

# x 軸がホライズンなので、ホライズンのフィルタは出さない
IGNORE_FILTERS = frozenset({"horizon"})


def render(tables, ctx: ViewContext) -> list[Chart]:
    charts = []
    for column, title in (("mean_ic", "平均 IC"), ("spread_per_period", "1期あたりのスプレッド")):
        df = nonempty(tables, "decay", "horizon", column, SIGNAL)
        if df is not None:
            charts.append(
                Chart(f"{title}（x = ホライズン）", line_over_ints(df, "horizon", column, SIGNAL))
            )
    return charts
