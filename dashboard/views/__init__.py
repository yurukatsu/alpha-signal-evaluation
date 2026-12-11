"""metric の専用ビュー。

``views/<metric の name>.py`` を置くと、その metric の専用ビューとして自動で登録される
（``_`` で始まるモジュールは対象外）。モジュールが持つもの:

- ``render(tables, ctx) -> list[Chart]``（必須）: フィルタ適用済みのテーブル
  （テーブル名 -> DataFrame）と ``ViewContext`` を受け取り、グラフを返す。ファイルを読まない。
  必要なテーブルや列がなければ、そのグラフを返さない（例外にしない）。
- ``TABLES``（任意）: グラフの下に開いた状態で出す表の名前。それ以外の表は折りたたむ。
- ``IGNORE_FILTERS``（任意）: このビューでは出さないフィルタの列
  （例: x 軸が horizon のビューでは ``{"horizon"}``）。
- ``PICK_SIGNAL_FROM``（任意）: グラフに描くシグナルを1つ選ばせるときの、選択肢を取るテーブル名。
  サイドバーに選択欄が出て、選んだシグナルが ``ctx.signal`` に入る（例: quantile の累積リターン）。

専用ビューのない metric は、表だけを表示する。
"""

import importlib
import pkgutil
from types import ModuleType

from ._common import Chart, ViewContext


def discover() -> dict[str, ModuleType]:
    """metric の name -> ビューのモジュール。"""
    out: dict[str, ModuleType] = {}
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if callable(getattr(module, "render", None)):
            out[info.name] = module
    return out


def main_tables(module: ModuleType | None) -> tuple[str, ...]:
    """開いた状態で出す表（専用ビューがなければ空 = すべて開く）。"""
    return tuple(getattr(module, "TABLES", ())) if module else ()


def signal_picker_table(module: ModuleType | None) -> str | None:
    """シグナルを1つ選ばせるときの、選択肢を取るテーブル名（なければ None）。"""
    return getattr(module, "PICK_SIGNAL_FROM", None) if module else None


def ignored_filters(module: ModuleType | None) -> frozenset[str]:
    """出さないフィルタの列。"""
    return frozenset(getattr(module, "IGNORE_FILTERS", ())) if module else frozenset()


__all__ = [
    "Chart",
    "ViewContext",
    "discover",
    "ignored_filters",
    "main_tables",
    "signal_picker_table",
]
