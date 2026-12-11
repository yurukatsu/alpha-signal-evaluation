import pandas as pd
from filters import Selection, apply_filters, filter_options


def _tables():
    return {
        "summary": pd.DataFrame(
            {
                "signal": ["b", "a", "b"],
                "returns": ["total"] * 3,
                "horizon": [3, 1, 1],
                "v": [1, 2, 3],
            }
        ),
        "cumulative": pd.DataFrame({"signal": ["c"], "returns": ["specific"], "v": [4]}),
        "matrix": pd.DataFrame([[1.0]], index=["a"], columns=["a"]),
    }


def test_options_in_order_of_appearance_and_horizon_sorted():
    options = filter_options(_tables())
    assert options == {
        "signal": ["b", "a", "c"],
        "returns": ["total", "specific"],
        "horizon": [1, 3],
    }
    assert all(type(h) is int for h in options["horizon"])


def test_ignored_and_absent_filters_are_not_offered():
    assert "horizon" not in filter_options(_tables(), ignore={"horizon"})
    assert filter_options({"t": pd.DataFrame({"x": [1]})}) == {}


def test_filters_apply_only_to_tables_with_the_column():
    out = apply_filters(_tables(), Selection(signals=("b",), returns="total", horizon=1))
    assert out["summary"]["v"].tolist() == [3]
    # horizon 列のない表にはホライズンのフィルタを適用しない
    assert out["cumulative"].empty  # returns が total でない
    assert out["matrix"].shape == (1, 1)


def test_no_selection_keeps_everything():
    tables = _tables()
    out = apply_filters(tables, Selection())
    assert all(out[k].equals(tables[k]) for k in tables)
