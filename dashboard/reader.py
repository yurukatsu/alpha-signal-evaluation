"""`alpha-eval run` の出力ディレクトリの読み込み（Streamlit に依存しない）。

読み込みの規則は README.md の §4 を参照。要点:

- ``run_info.json`` を正とし、ディレクトリの中身は信用しない（前回の実行のファイルが残るため）。
  表示してよい metric は ``status`` が ``ok`` のものだけ。
- 形式は ``config.output.formats`` に含まれ、かつファイルが存在するものだけを候補にし、
  両方あれば parquet を読む。
- csv の次元の列（日付キー・シグナル名など）は文字列のまま読む。

このモジュールは ``alpha_signal_evaluation`` を import しない。依存しているのは出力ファイルの
形式だけ（README.md の §7）。
"""

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, TypeAlias

import pandas as pd

RUN_INFO = "run_info.json"

# 形式と拡張子。並びは優先順（両方あれば parquet を読む）
FORMAT_SUFFIXES: dict[str, str] = {"parquet": ".parquet", "csv": ".csv"}

# 書き出し中の一時ファイルの接頭辞（report/writers.py の ``.tmp-<名前>``）
TMP_PREFIX = ".tmp-"

# csv で文字列として読む次元の列（日付キーは文字列、コードの先頭の 0 を保つ）
STRING_COLUMNS = ("date", "signal", "returns", "portfolio", "a", "b")

# index 付きで書かれた csv の先頭の列（index 名がないと pandas はこの名前を付ける）
CSV_INDEX_COLUMN = "Unnamed: 0"

# 整数に揃える次元の列
INT_COLUMNS = ("horizon", "quantile", "lag")

# カテゴリ系 metric の params.column の既定値（本体の data/columns.py の CATEGORY と同じ）
DEFAULT_CATEGORY_COLUMN = "category"

Signature: TypeAlias = tuple[int, int]


class RunNotFoundError(Exception):
    """指定したパスが出力ディレクトリ（``run_info.json`` のあるディレクトリ）でない。"""


@dataclass(frozen=True)
class MetricEntry:
    """表示してよい（``status`` が ``ok`` の）metric。

    Attributes:
        key: 出力ディレクトリ名（config の ``id``、なければ ``name``）。
        name: metric の登録名。専用ビューの選択に使う。
        params: config に書かれた params（既定値は補われていない）。
        notes: metric の注記。
    """

    key: str
    name: str
    params: Mapping[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    @property
    def category_column(self) -> str:
        """カテゴリの列名（``params.column``、なければ既定値）。"""
        value = self.params.get("column")
        return value if isinstance(value, str) and value else DEFAULT_CATEGORY_COLUMN


@dataclass(frozen=True)
class RunInfo:
    """``run_info.json`` の中身。

    Attributes:
        path: 出力ディレクトリ。
        state: ``running`` / ``finished`` / ``aborted``。古い形式（キーがない）なら None。
        created_at: 最終更新時刻（ISO 形式・ローカル時刻）。実行の開始時刻ではない。
        pending: まだ書き出されていない metric の key。
        status: metric ごとの状態のレコード。
        errors: 失敗した metric のトレースバック全文。
        warnings: データの検証・準備中の警告。
        notes: metric ごとの注記。
        config: 実行時の config（``EvaluationConfig.model_dump``）。
    """

    path: Path
    state: str | None
    created_at: str | None
    pending: tuple[str, ...]
    status: tuple[Mapping[str, Any], ...]
    errors: Mapping[str, str]
    warnings: tuple[str, ...]
    notes: Mapping[str, list[str]]
    config: Mapping[str, Any] | None

    @property
    def formats(self) -> tuple[str, ...]:
        """読む候補の形式（優先順）。config に記録がなければ parquet / csv の両方。"""
        output = (self.config or {}).get("output") or {}
        written = output.get("formats")
        if not written:
            return tuple(FORMAT_SUFFIXES)
        return tuple(f for f in FORMAT_SUFFIXES if f in written)

    @property
    def metrics(self) -> list[MetricEntry]:
        """表示してよい metric（``status`` が ``ok``）。並びは ``status`` の順。"""
        params = _params_by_key(self.config)
        out = []
        for record in self.status:
            if record.get("status") != "ok":
                continue
            key = str(record.get("metric"))
            out.append(
                MetricEntry(
                    key=key,
                    name=str(record.get("name") or key),
                    params=params.get(key, {}),
                    notes=tuple(self.notes.get(key, [])),
                )
            )
        return out

    @property
    def failed(self) -> list[Mapping[str, Any]]:
        """失敗した metric の ``status`` レコード。"""
        return [r for r in self.status if r.get("status") == "failed"]

    def metric(self, key: str) -> MetricEntry | None:
        """表示してよい metric を key で引く（なければ None）。"""
        return next((m for m in self.metrics if m.key == key), None)


@dataclass(frozen=True)
class MetricTables:
    """1つの metric のテーブル。

    Attributes:
        tables: テーブル名 -> DataFrame（並びはテーブル名順）。
        errors: 読み込みに失敗したテーブル名 -> エラーメッセージ。
    """

    tables: dict[str, pd.DataFrame]
    errors: dict[str, str]


def resolve_run_dir(text: str, cwd: Path | None = None) -> Path:
    """入力されたパスを出力ディレクトリに解決する。

    ``~`` を展開し、相対パスは ``cwd``（省略時はカレントディレクトリ）を基準にする。

    Raises:
        RunNotFoundError: ``run_info.json`` のあるディレクトリでない。
    """
    text = text.strip()
    if not text:
        raise RunNotFoundError("パスが空です。")
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = (cwd or Path.cwd()) / path
    path = path.resolve()
    if not (path / RUN_INFO).is_file():
        raise RunNotFoundError(f"{path} に {RUN_INFO} がありません。")
    return path


def signature(path: Path) -> Signature:
    """ファイルの (更新時刻 ns, サイズ)。変更の検出とキャッシュのキーに使う。"""
    st = path.stat()
    return (st.st_mtime_ns, st.st_size)


def read_run_info(run_dir: Path) -> RunInfo:
    """``run_info.json`` を読む。"""
    with open(run_dir / RUN_INFO, encoding="utf-8") as f:
        raw = json.load(f)
    return RunInfo(
        path=run_dir,
        state=raw.get("state"),
        created_at=raw.get("created_at"),
        pending=tuple(raw.get("pending") or ()),
        status=tuple(raw.get("status") or ()),
        errors=raw.get("errors") or {},
        warnings=tuple(raw.get("warnings") or ()),
        notes=raw.get("notes") or {},
        config=raw.get("config"),
    )


def list_tables(run_dir: Path, key: str, formats: tuple[str, ...]) -> dict[str, Path]:
    """metric のテーブル名 -> 読むファイル。

    ``formats`` の形式のファイルだけを候補にし、同じテーブルに複数あれば ``formats`` の
    先頭の形式を選ぶ。一時ファイル（``.tmp-*``）とドットファイルは無視する。
    """
    directory = run_dir / key
    if not directory.is_dir():
        return {}
    found: dict[str, dict[str, Path]] = {}
    suffix_to_format = {FORMAT_SUFFIXES[f]: f for f in formats}
    for path in directory.iterdir():
        if path.name.startswith(".") or not path.is_file():
            continue
        fmt = suffix_to_format.get(path.suffix)
        if fmt is not None:
            found.setdefault(path.stem, {})[fmt] = path
    out = {}
    for table in sorted(found):
        candidates = found[table]
        fmt = next(f for f in formats if f in candidates)
        out[table] = candidates[fmt]
    return out


def read_table(path: Path, category_column: str = DEFAULT_CATEGORY_COLUMN) -> pd.DataFrame:
    """テーブルを1つ読む。

    次元の列（``STRING_COLUMNS`` とカテゴリの列）は、形式によらず文字列にそろえる
    （parquet でもカテゴリが業種コードの整数のことがある。欠損は欠損のまま）。

    csv は BOM 付き UTF-8 として読む。欠損は空欄だけ（本体の writer は欠損を空欄で書く）とし、
    ``"NA"`` や ``"None"`` のような文字列は値として残す。``INT_COLUMNS`` は、すべての値が整数に
    等しいときだけ整数にする。index 付きで書かれた csv（先頭の列名が空）はその列を文字列の
    index に戻す。空のファイルは列のない空の DataFrame になる。parquet は型をそのまま使う。
    """
    text_columns = (*STRING_COLUMNS, category_column)
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
        for column in text_columns:
            if column in df.columns:
                df[column] = _as_text(df[column])
        return df

    dtype = {c: str for c in (*text_columns, CSV_INDEX_COLUMN)}
    try:
        df = pd.read_csv(
            path, encoding="utf-8-sig", dtype=dtype, keep_default_na=False, na_values=[""]
        )
    except pd.errors.EmptyDataError:
        return pd.DataFrame()
    if len(df.columns) and df.columns[0] == CSV_INDEX_COLUMN:
        df = df.set_index(CSV_INDEX_COLUMN)
        df.index.name = None
    for column in INT_COLUMNS:
        if column in df.columns:
            values = pd.to_numeric(df[column], errors="coerce")
            if values.notna().all() and (values % 1 == 0).all():
                df[column] = values.astype("int64")
    return df


def _as_text(values: pd.Series) -> pd.Series:
    """次元の列を文字列にする（欠損は欠損のまま。整数に等しい小数は整数の表記にする）。"""
    if pd.api.types.is_string_dtype(values) or values.dtype == object:
        return values

    def convert(v: Any) -> Any:
        if pd.isna(v):
            return v
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)

    return values.map(convert)


TableReader: TypeAlias = Callable[[Path, str], pd.DataFrame]


def load_metric(
    run_dir: Path,
    entry: MetricEntry,
    formats: tuple[str, ...],
    reader: TableReader = read_table,
) -> MetricTables:
    """metric のテーブルをすべて読む。読めないテーブルはエラーとして記録し、他は読む。

    Args:
        reader: テーブルを1つ読む関数（app はキャッシュ付きの関数を渡す）。
    """
    tables: dict[str, pd.DataFrame] = {}
    errors: dict[str, str] = {}
    try:
        paths = list_tables(run_dir, entry.key, formats)
    except OSError as e:
        return MetricTables({}, {"*": f"{type(e).__name__}: {e}"})
    for table, path in paths.items():
        try:
            tables[table] = reader(path, entry.category_column)
        except Exception as e:  # noqa: BLE001 - テーブル単位で隔離する
            errors[table] = f"{type(e).__name__}: {e}"
    return MetricTables(tables, errors)


def load_consistent[T](
    run_dir: Path, load: Callable[[RunInfo], T], retries: int = 1
) -> tuple[RunInfo, T, bool]:
    """``run_info.json`` と、それに基づく読み込みを、書き換えに巻き込まれないように行う。

    読み込みの前後で ``run_info.json`` の (更新時刻, サイズ) を比べ、変わっていたら
    ``retries`` 回まで読み直す。

    Returns:
        (run_info, load の結果, 安定していたか)。最後まで変わり続けた場合は False
        （実行中の run が書き込み中）。
    """
    path = run_dir / RUN_INFO
    for attempt in range(retries + 1):
        before = signature(path)
        info = read_run_info(run_dir)
        result = load(info)
        if signature(path) == before:
            return info, result, True
        if attempt == retries:
            return info, result, False
    raise AssertionError("unreachable")


def _params_by_key(config: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    """config の metrics を key（``id``、なければ ``name``）-> params にする。"""
    out: dict[str, Mapping[str, Any]] = {}
    for m in (config or {}).get("metrics") or []:
        key = m.get("id") or m.get("name")
        if key:
            out[str(key)] = m.get("params") or {}
    return out


def minutes_since(created_at: str | None, now: float | None = None) -> float | None:
    """``created_at``（ローカル時刻の ISO 形式）からの経過分。解釈できなければ None。

    Args:
        now: 現在時刻（UNIX 時刻）。省略時は ``time.time()``。
    """
    if not created_at:
        return None
    try:
        ts = datetime.fromisoformat(created_at)
    except ValueError:
        return None
    # ローカル時刻（タイムゾーンなし）なら、UNIX 時刻もローカル時刻として解釈する
    stamp = ts.timestamp()
    return ((now if now is not None else time.time()) - stamp) / 60


__all__ = [
    "MetricEntry",
    "MetricTables",
    "RunInfo",
    "RunNotFoundError",
    "load_consistent",
    "load_metric",
    "list_tables",
    "minutes_since",
    "read_run_info",
    "read_table",
    "resolve_run_dir",
    "signature",
]
