"""FastAPI アプリケーション。api.evaluate() / api.validate() を呼ぶ薄いラッパー。

CLI（``cli.main``）のコマンドと1対1に対応する:

- ``POST /run``: ``alpha-eval run`` と同じ。評価を実行して結果を書き出す（``api.evaluate()``）
- ``POST /validate``: ``alpha-eval validate`` と同じ。計算せずに config を検証する
  （``api.validate()``）
- ``GET /metrics``: ``alpha-eval metrics list`` と同じ。登録済みの metric とパラメータを返す

レイヤー上は cli と同じ最上位で、リクエストの解釈・``.env`` の読み込み・結果の JSON 化と
HTTP ステータスだけを担う。評価のロジックは持たない。config のパスはサーバー上のパスで、
相対パスはサーバーの実行ディレクトリが基準（CLI と同じ）。

HTTP ステータス:

- 200: 実行・検証できた。失敗した metric や意味の検証のエラーがあっても 200 で、``ok`` が false
  になる（``/run`` の場合、他の metric の結果は書き出し済み）。
- 404: config ファイルが存在しない。
- 422: config の構造の検証（pydantic）に失敗した、``/run`` で意味の検証に失敗した
  （計算せず、何も書かない）、またはリクエストの形式の誤り。``detail`` はエラーメッセージのリスト。
- 500: データ読み込み中の例外など、CLI ならトレースバックで終了する場合。
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from dotenv import find_dotenv, load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, ValidationError

from ..api import evaluate, validate
from ..config import EvaluationConfig, load_config
from ..metrics.registry import list_metrics
from ..validation import ConfigValidationError


@asynccontextmanager
async def _lifespan(_: FastAPI):
    """起動時の前処理（ログ設定と ``.env`` の読み込み）。CLI の共通の前処理と同じ。

    ルートのログレベルを INFO にする（ログの出力先がまだなければ）。DB の認証情報・ホスト名は
    環境変数から読むため、実行ディレクトリから親へ向かって探した ``.env`` があれば読み込む
    （既に設定されている環境変数は上書きしない）。
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # 認証情報は環境変数から読む。実行ディレクトリの .env があれば読み込む
    load_dotenv(find_dotenv(usecwd=True))
    yield


# リバースプロキシ越しに開く場合の接頭辞は、起動オプション（uvicorn --root-path）で渡す
app = FastAPI(title="Alpha signal evaluation", lifespan=_lifespan)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunRequest(_Request):
    """``POST /run`` の本文（``alpha-eval run`` の引数）。

    Attributes:
        config: config.yaml のパス（サーバー上）。
        n_jobs: config の ``execution.n_jobs`` を上書きする並列数（``--n-jobs``）。
        output_dir: config の ``output.dir`` を上書きする出力先（``--output-dir``）。
            相対パスはサーバーの実行ディレクトリが基準。
    """

    config: Path
    n_jobs: int | None = None
    output_dir: Path | None = None


class ValidateRequest(_Request):
    """``POST /validate`` の本文（``alpha-eval validate`` の引数）。

    Attributes:
        config: config.yaml のパス（サーバー上）。
        skip_files: データファイルの確認（存在と、見出しの列名）を省略するか（``--skip-files``）。
    """

    config: Path
    skip_files: bool = False


class MetricStatus(BaseModel):
    """metric 1つの実行状況（``alpha-eval run`` が表示する表の1行）。"""

    metric: str
    name: str
    status: Literal["ok", "failed"]
    elapsed_sec: float


class RunResponse(BaseModel):
    """``POST /run`` の結果。

    Attributes:
        ok: すべての metric が成功したか（CLI の終了コード 0 / 1 に当たる）。
        status: metric ごとの実行状況（config の順序）。
        warnings: 検証とデータ準備の警告。
        errors: 失敗した metric のキー -> トレースバック。
        output_dir: 結果の書き出し先。
    """

    ok: bool
    status: list[MetricStatus]
    warnings: list[str]
    errors: dict[str, str]
    output_dir: str


class ValidateResponse(BaseModel):
    """``POST /validate`` の結果。

    Attributes:
        ok: エラーがないか（CLI の終了コード 0 / 1 に当たる）。
        errors: 意味の検証のエラー。
        warnings: 警告。
    """

    ok: bool
    errors: list[str]
    warnings: list[str]


class MetricInfo(BaseModel):
    """登録済みの metric 1つ（``alpha-eval metrics list`` の1項目）。

    Attributes:
        name: metric の名前。
        description: 説明。
        requires: 要求データ（名前順）。
        params: パラメータ名 -> 既定値（JSON）。
        params_schema: パラメータ名 -> JSON Schema（``metrics list --verbose`` の表示）。
    """

    name: str
    description: str
    requires: list[str]
    params: dict[str, Any]
    params_schema: dict[str, Any]


def _load(config: Path) -> EvaluationConfig:
    """config.yaml を読み込む。ファイルがなければ 404、構造の検証エラーは 422 にする。

    それ以外の例外（YAML の構文エラー等）はそのまま送出される（500）。

    Raises:
        HTTPException: ファイルが存在しない場合（404）、構造の検証に失敗した場合（422）。
    """
    if not config.is_file():
        raise HTTPException(404, f"Config not found: {config}")
    try:
        return load_config(config)
    except ValidationError as e:
        raise HTTPException(422, _messages(e)) from None


def _messages(e: ValidationError) -> list[str]:
    """pydantic のエラーを ``場所: メッセージ`` の文字列のリストにする。"""
    errors = e.errors(include_url=False, include_context=False, include_input=False)
    return [f"{'.'.join(map(str, err['loc'])) or '(root)'}: {err['msg']}" for err in errors]


@app.post("/run")
def run(request: RunRequest) -> RunResponse:
    """config.yaml に従って評価を実行し、結果を書き出す（``alpha-eval run``）。

    ``api.evaluate(save=...)`` で評価し、完了した metric から順に結果を書き出す。評価が
    終わるまで応答しない。書き出し先は ``output_dir``（省略時は config の ``output.dir``）。
    一部の metric が失敗しても他の結果は書き出したうえで、``ok: false`` と ``errors`` を返す。
    config の意味の検証でエラーがあった場合は、計算せずに 422 を返す。
    """
    cfg = _load(request.config)
    out = Path(request.output_dir or cfg.output.dir)
    try:
        report = evaluate(cfg, n_jobs=request.n_jobs, save=out)
    except ConfigValidationError as e:
        raise HTTPException(422, e.errors) from None
    return RunResponse(
        ok=report.ok,
        status=report.status().drop(columns="error").to_dict("records"),
        warnings=report.warnings,
        errors=report.errors,
        output_dir=str(out),
    )


@app.post("/validate")
def validate_endpoint(request: ValidateRequest) -> ValidateResponse:
    """計算せずに config を検証する（``alpha-eval validate``）。

    構造の検証に失敗した場合は 422、それ以外はエラーがあっても 200 で ``ok: false`` を返す。
    """
    report = validate(_load(request.config), check_files=not request.skip_files)
    return ValidateResponse(ok=report.ok, errors=report.errors, warnings=report.warnings)


@app.get("/metrics")
def metrics() -> list[MetricInfo]:
    """登録済みの metric とパラメータ一覧（``alpha-eval metrics list``）。

    同梱の metric と entry points で登録された外部 metric を名前順に返す。パラメータの
    既定値（``params``）と JSON Schema（``params_schema``）を両方含める。
    """
    out = []
    for name, cls in list_metrics().items():
        properties = cls.Params.model_json_schema().get("properties", {})
        # default_factory の既定値は JSON Schema に出ないため、インスタンスから取る
        defaults = cls.Params().model_dump(mode="json")
        out.append(
            MetricInfo(
                name=name,
                description=cls.description,
                requires=sorted(cls.requires),
                params={param: defaults.get(param) for param in properties},
                params_schema=properties,
            )
        )
    return out


__all__ = ["app"]
