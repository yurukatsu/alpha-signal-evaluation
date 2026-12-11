"""``factor_correlation``: 相関行列のヒートマップ。"""

from ._common import Chart, ViewContext, heatmap

TABLES = ("pairs",)


def render(tables, ctx: ViewContext) -> list[Chart]:
    matrix = tables.get("matrix")
    if matrix is None or matrix.empty:
        return []
    return [Chart("平均相関の行列", heatmap(matrix))]
