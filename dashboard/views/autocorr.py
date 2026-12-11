"""``autocorr``: x = ラグの自己相関（acf）の折れ線。"""

from ._common import SIGNAL, Chart, ViewContext, line_over_ints, nonempty

TABLES = ("summary",)


def render(tables, ctx: ViewContext) -> list[Chart]:
    df = nonempty(tables, "summary", "lag", "acf", SIGNAL)
    if df is None:
        return []
    return [Chart("シグナルの自己相関（x = ラグ）", line_over_ints(df, "lag", "acf", SIGNAL))]
