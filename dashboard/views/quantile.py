"""``quantile``: 分位ごとの平均リターンの棒と、累積リターンの折れ線（h = 1 のみ）。"""

from ._common import PORTFOLIO, SIGNAL, Chart, ViewContext, grouped_bar, line_over_dates, nonempty

TABLES = ("summary",)

# 累積リターンの折れ線は、このテーブルのシグナルから1つ選んで描く
PICK_SIGNAL_FROM = "cumulative"

CUMULATIVE_CAPTION = "累積リターンは h = 1 のときだけ出力される（ホライズンのフィルタは効かない）。"


def render(tables, ctx: ViewContext) -> list[Chart]:
    charts = []
    summary = nonempty(tables, "summary", PORTFOLIO, "arith_mean", SIGNAL)
    if summary is not None:
        title = "分位ポートフォリオの平均リターン（算術平均）"
        if ctx.horizon is not None:
            title += f"（h = {ctx.horizon}）"
        charts.append(Chart(title, grouped_bar(summary, PORTFOLIO, "arith_mean", SIGNAL)))
    charts += cumulative_chart(tables, PICK_SIGNAL_FROM, "累積リターン", ctx.signal)
    return charts


def cumulative_chart(tables, name: str, title: str, signal: str | None) -> list[Chart]:
    """1つのシグナルの累積リターンの折れ線（色 = ポートフォリオ）。

    ``signal`` が None またはテーブルにないときは、テーブルの先頭のシグナルを描く。
    """
    df = nonempty(tables, name, "date", PORTFOLIO, "cumulative_return", SIGNAL)
    if df is None:
        return []
    signals = df[SIGNAL].dropna().unique().tolist()
    if not signals:
        return []
    if signal not in signals:
        signal = signals[0]
    part = df[df[SIGNAL] == signal]
    return [
        Chart(
            f"{title}: {signal}（h = 1）",
            line_over_dates(part, "cumulative_return", PORTFOLIO),
            CUMULATIVE_CAPTION,
        )
    ]
