import math

import numpy as np
import pandas as pd
import views
from views._common import ViewContext, date_axis, pivot_unique


def test_discover_finds_builtin_views_and_skips_private_modules():
    found = views.discover()
    assert set(found) == {
        "ic",
        "quantile",
        "category_ic",
        "category_quantile",
        "category_returns",
        "alpha_decay",
        "autocorr",
        "factor_correlation",
    }
    assert views.ignored_filters(found["alpha_decay"]) == {"horizon"}
    assert views.main_tables(found["ic"]) == ("summary",)
    assert views.main_tables(None) == ()


def test_date_axis_formats():
    assert date_axis(pd.Series(["20240131"])).iloc[0] == pd.Timestamp("2024-01-31")
    assert date_axis(pd.Series(["202401"])).iloc[0] == pd.Timestamp("2024-01-01")
    assert date_axis(pd.Series(["2024-01", "x"])).tolist() == ["2024-01", "x"]


def test_missing_values_are_drawn_as_gaps():
    df = pd.DataFrame(
        {
            "date": ["20240131", "20240229", "20240331"],
            "ic": [0.1, np.nan, 0.2],
            "signal": ["a"] * 3,
            "returns": ["total"] * 3,
            "horizon": [1] * 3,
        }
    )
    charts = views.discover()["ic"].render({"timeseries": df}, ViewContext(horizon=1))
    (trace,) = charts[0].figure.data
    assert len(trace.y) == 3 and math.isnan(trace.y[1])  # 行を落とさず、0 埋めもしない
    assert not trace.connectgaps
    assert charts[0].title.endswith("（h = 1）")


def test_views_return_nothing_without_their_tables():
    for module in views.discover().values():
        assert module.render({}, ViewContext()) == []
        assert module.render({"summary": pd.DataFrame()}, ViewContext()) == []


def test_pivot_unique_refuses_to_aggregate():
    df = pd.DataFrame({"c": ["x", "x"], "s": ["a", "a"], "v": [1.0, 2.0]})
    assert pivot_unique(df, "c", "s", "v") is None
    ok = pivot_unique(df.iloc[:1], "c", "s", "v")
    assert ok.loc["x", "a"] == 1.0


def test_category_ic_uses_params_column():
    df = pd.DataFrame({"sector": ["S0", "S1"], "signal": ["a", "a"], "mean_ic": [0.1, -0.1]})
    charts = views.discover()["category_ic"].render(
        {"summary": df}, ViewContext(category_column="sector")
    )
    assert len(charts) == 1


def test_cumulative_draws_only_the_picked_signal():
    df = pd.DataFrame(
        {
            "date": ["20240131", "20240229"] * 2,
            "portfolio": ["spread"] * 4,
            "cumulative_return": [0.1, 0.2, 0.3, 0.4],
            "signal": ["a", "a", "b", "b"],
            "returns": ["total"] * 4,
        }
    )
    module = views.discover()["quantile"]
    assert views.signal_picker_table(module) == "cumulative"
    (chart,) = module.render({"cumulative": df}, ViewContext(signal="b"))
    assert chart.title.startswith("累積リターン: b")
    assert list(chart.figure.data[0].y) == [0.3, 0.4]
    # 選んだシグナルがなければ先頭
    (chart,) = module.render({"cumulative": df}, ViewContext(signal="zzz"))
    assert chart.title.startswith("累積リターン: a")


def test_category_axes_are_categorical():
    # 数値に見える業種コードでも等間隔のカテゴリの軸にする
    summary = pd.DataFrame(
        {
            "category": ["3050", "9050"],
            "signal": ["a", "a"],
            "returns": ["total"] * 2,
            "horizon": [1, 1],
            "portfolio": ["spread", "spread"],
            "arith_mean": [0.1, 0.2],
            "mean_ic": [0.1, 0.2],
        }
    )
    (heat,) = views.discover()["category_ic"].render({"summary": summary}, ViewContext())
    assert heat.figure.layout.yaxis.type == "category"
    (bar,) = views.discover()["category_quantile"].render({"summary": summary}, ViewContext())
    assert bar.figure.layout.xaxis.type == "category"
