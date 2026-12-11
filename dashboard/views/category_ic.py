"""``category_ic``: カテゴリ × シグナルの mean_ic のヒートマップ。"""

from ._common import SIGNAL, Chart, ViewContext, heatmap, nonempty, pivot_unique

TABLES = ("summary",)


def render(tables, ctx: ViewContext) -> list[Chart]:
    column = ctx.category_column
    df = nonempty(tables, "summary", column, SIGNAL, "mean_ic")
    if df is None:
        return []
    matrix = pivot_unique(df, column, SIGNAL, "mean_ic")
    if matrix is None:
        return []
    title = "カテゴリ別の平均 IC"
    if ctx.horizon is not None:
        title += f"（h = {ctx.horizon}）"
    return [Chart(title, heatmap(matrix))]
