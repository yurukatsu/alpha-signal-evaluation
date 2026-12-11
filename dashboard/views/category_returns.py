"""``category_returns``: カテゴリ別の累積リターンの折れ線（h = 1 のみ）。"""

from ._common import Chart, ViewContext, line_over_dates, nonempty
from .quantile import CUMULATIVE_CAPTION

TABLES = ("summary",)


def render(tables, ctx: ViewContext) -> list[Chart]:
    column = ctx.category_column
    df = nonempty(tables, "cumulative", "date", column, "cumulative_return")
    if df is None:
        return []
    return [
        Chart(
            "カテゴリ別の累積リターン（h = 1）",
            line_over_dates(df, "cumulative_return", column),
            CUMULATIVE_CAPTION,
        )
    ]
