"""``ic``: IC の時系列の折れ線（色 = シグナル）。"""

from ._common import SIGNAL, Chart, ViewContext, line_over_dates, nonempty

TABLES = ("summary",)


def render(tables, ctx: ViewContext) -> list[Chart]:
    df = nonempty(tables, "timeseries", "date", "ic", SIGNAL)
    if df is None:
        return []
    return [Chart(_title("IC の時系列", ctx), line_over_dates(df, "ic", SIGNAL))]


def _title(text: str, ctx: ViewContext) -> str:
    return text if ctx.horizon is None else f"{text}（h = {ctx.horizon}）"
