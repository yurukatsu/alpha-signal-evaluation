"""``category_quantile``: カテゴリ中立の累積リターンと、カテゴリ別のスプレッドの棒。"""

from ._common import PORTFOLIO, SIGNAL, Chart, ViewContext, grouped_bar, nonempty
from .quantile import cumulative_chart

TABLES = ("neutral_summary", "summary")

# 累積リターンの折れ線は、このテーブルのシグナルから1つ選んで描く
PICK_SIGNAL_FROM = "neutral_cumulative"


def render(tables, ctx: ViewContext) -> list[Chart]:
    charts = cumulative_chart(tables, PICK_SIGNAL_FROM, "カテゴリ中立の累積リターン", ctx.signal)
    column = ctx.category_column
    summary = nonempty(tables, "summary", column, PORTFOLIO, "arith_mean", SIGNAL)
    if summary is not None:
        spread = summary[summary[PORTFOLIO] == "spread"]
        if not spread.empty:
            title = "カテゴリ別のスプレッド（算術平均）"
            if ctx.horizon is not None:
                title += f"（h = {ctx.horizon}）"
            charts.append(Chart(title, grouped_bar(spread, column, "arith_mean", SIGNAL)))
    return charts
