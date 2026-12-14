# AGENTS.md

株式アルファシグナルの評価モジュール。最優先は **拡張性**（他の運用者が `metrics/` に1ファイル置くだけで指標を追加できること）。

## コマンド

- テスト: `uv run pytest`
- Lint / format: `uv run ruff check src tests` / `uv run ruff format src tests`
- CLI: `uv run alpha-eval {run,validate,metrics list} ...`
- ダッシュボード: `uv run --group app streamlit run dashboard/app.py [-- <出力ディレクトリ>]`
- REST API: `uv run uvicorn alpha_signal_evaluation.server:app [--root-path /proxy/8000]`（extra `server`。dev group にも含まれる。プロキシ越しなら `--root-path`）

## 必ず守る原則

1. **時点合わせは `pipeline/preprocess.py` に閉じ込める。** フォワードリターン計算・ラグ・カレンダー整列を metrics で行わない。
   metrics はシグナルとリターンを `DataBundle.aligned()` で取り出すだけ。時点合わせを変更したら
   `tests/pipeline/test_time_alignment.py` と `tests/test_end_to_end.py::test_file_pipeline_is_time_aligned` を必ず通す。
2. **欠損は欠損のまま。** リターンを 0 埋めしない（集約は `min_count=1`、ローリングは `min_periods=h`）。
   範囲外のリターン（`valid_range`）はデータの誤りとして preprocess で欠損にする。統計的な外れ値の処理
   （ウィンソライズ等）が必要なら metric のパラメータで行い、読み込み側には入れない。
3. **設定ミスは計算前にすべて検出する。** 構造は `config.py`（pydantic、`extra="forbid"`）、
   意味（カレンダー・レジストリ・ファイル存在）は `validation.py`。新しい設定項目を足したら両方を検討する。
4. **認証情報・接続先ホスト名はコードにも config にも書かない。** 環境変数から読む（`io/db/config.py`）。
   公開リポジトリのため、社内のホスト名・IP アドレス・URL もコミットしない。

## レイヤーと依存方向

```
cli / server → api → validation / pipeline → data → io
                                 metrics → data.bundle
                                 report  → pipeline.runner
```

- `cli/`・`server/`: どちらも `api` を呼ぶだけ。`server/`（FastAPI）は CLI のコマンドを REST にしたもので、
  CLI にない機能を足さない。CLI のコマンド・引数を変えたら `server/` と `tests/test_server.py` も合わせる。
- `io/`: 物理的な入出力（ファイル読み込み、DB、キャッシュ）。`data/` の型を知らない。
  `io/db` は社内ライブラリ namdb v0.1.2 の構成（`config.py` / `client.py` / `drivers/`）をそのまま取り込んでいる。
  接続先を足すときは `config.py` に Config を追加する（`connections.py` が DB 名で自動的に引けるようにする）。
- `data/`: カレンダー、ColumnMap（role → 実カラム名）、日付キー・銘柄コードの正規化（`keys.py`）、
  ソースの読み込み（`loaders.py`）、`DataBundle`。
  `barra.py` は `source: barra` の読み込み（SQL・単位の換算・BID → nri_code・USD 換算）。期間集約は preprocess が行う。
- `pipeline/preprocess.py`: 期間集約・フォワードリターン・ユニバース適用・`DataBundle` の組み立て。
- `pipeline/runner.py`: metrics の実行（並列時は `DataBundle` を initializer で1回だけ渡す）。失敗は metric 単位で隔離。
  metric が終わるたびに `on_result` で呼び出し側に知らせる（書き出しは扱わない）。
- `metrics/`: `DataBundle` → `MetricResult` のみ。データ取得・出力をしない。`_` 始まりのモジュールは自動探索の対象外。
- `report/`: 出力形式の処理（parquet / csv / xlsx / run_info.json）。日付ごとの断面（`output.by_date`）は
  `date` 列を持つテーブルを report 側で切り出すだけで、metric 側の対応は不要（時系列のテーブルには `date` 列を持たせる）。
  `incremental.py` は逐次書き出し（`evaluate(save=...)`、CLI の既定）。途中で落ちてもそれまでの結果を残すため、
  出力に手を入れるときは「metric 1つ分だけ書く」「最後に全体を書く」の両方で同じ結果になるようにする。
  出力（ディレクトリ構成・テーブル名・列名・`run_info.json`）を変えたら、それを読む `dashboard/`（Streamlit の閲覧用。
  仕様は `dashboard/README.md`）のテスト `uv run --group app pytest dashboard/tests` も通す。

## 規約

- 日付キーは文字列（`yyyymmdd` / `yyyymm`）のまま扱う。`asset_id` も文字列に揃える。
- 内部のカラム名は role 名（`date`, `asset_id`, `category`, `factor`, `value`）。定数は `data/columns.py`。
- metric のパラメータは `MetricParams`（pydantic）で定義し、全項目にデフォルト値を持たせる。
  signals / returns / horizons を持つ場合は `SignalReturnParams` を継承すると存在チェックが自動で入る。
- リターン系列の名前は自由（`total` / `specific` 以外も可）。複数期間の束ね方は系列ごとに config の
  `aggregation`（`cumprod` = 複利、`cumsum` = 加算）で指定し、`DataBundle.return_aggregations` で参照する。
- 期間をまたぐリターン集計は `ReturnAggregation`（算術平均と幾何平均を両方出す、累積は系列の `aggregation` が
  既定で、metric の `aggregation.cumulative` で系列名ごとに変更可）。
- リスクモデルの `factor_covariance` はソースによらず index=(date, factor)、columns=ファクターの正方行列（年率の小数²）。
- 型エイリアスは `TypeAlias` で書く。コメント・docstring は日本語。

## ドキュメント

利用者向けのマニュアルは `docs/`（目次は `docs/README.md`）。コードを変更したら対応する文書も更新する
（どの変更でどの文書を直すかは `docs/README.md` の「マニュアルの保守」）。metric の契約
（`metrics/base.py`・`data/bundle.py`・`metrics/_common.py`）を変えたら、`docs/06_ai_prompt.md` のプロンプトも直す。

## 未実装・未決事項

- metrics: `factor_exposure`, `residual_ic`, `spread_factor_regression`, `risk_decomposition`, `brinson`
- `portfolios`（config では枠だけ予約。指定するとエラー）、ベンチマークウェイト
- preprocess の整合チェック（トータル ≈ エクスポージャー × ファクターリターン + スペシフィック）
- `specific_risk` はソースの形式のまま読み込んでいる（.dat の具体的な形式が未確定。合成データでは仮に `specific_risk` 列）
- Barra の `specific_risk`
- `read_sql` の速度実測（遅ければ chunksize / connectorx）、`report/` の html 出力
