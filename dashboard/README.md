# ダッシュボード

`alpha-eval run` の出力ディレクトリを指定すると、そこにある metric の結果をグラフと表で表示する、
簡易的な Streamlit アプリ。この README は仕様書を兼ねる（§1 以降）。

## 使い方

リポジトリのルートで:

```sh
uv run --group app streamlit run dashboard/app.py                            # サイドバーでパスを入力
uv run --group app streamlit run dashboard/app.py -- examples/japan/output   # パスの初期値を渡す
```

ブラウザでサイドバーに出力ディレクトリ（`output.dir`。`run_info.json` のあるディレクトリ）を
入力し、metric を選ぶ。結果を書き換えたら「再読み込み」を押す（自動更新はしない）。

csv でも parquet でも読めるが、型と index がそのまま残る parquet を `output.formats` に入れておくと確実。

## 1. 方針

- **出力ディレクトリを読むだけ。** 評価の実行、config の編集、出力ディレクトリへの書き込み・掃除はしない。
- **新しい計算をしない。** 出力済みのテーブルを絞り込み・並べ替え・描画するだけにする。
  累積 IC・ローリング平均・ドローダウンなどが必要になったら、metric として本体に追加する
  （ダッシュボードの数値と metric の出力が食い違う「もう1つの計算系」を作らないため）。
- **`dashboard/` の中で完結させる。** コード・テスト・この仕様を `dashboard/` に置き、
  `alpha_signal_evaluation` パッケージを import しない。本体との接点は**出力ファイルの形式だけ**
  （§7）。
- **本体の出力側（`report/`、`run_info.json`）は変更しない。** そのため残る制約は §8 にまとめる。
- **欠損は欠損のまま描く。** 線は途切れとして描き、0 埋めや描画前の `dropna` をしない（AGENTS.md の原則2と同じ）。
- 利用形態は**信頼できるネットワーク内で使う**ことを前提にする（認証・ホスティングは対象外。§2 の起動を参照）。

## 2. 配置・依存・起動

```
dashboard/
  README.md          # この仕様
  app.py             # Streamlit のエントリポイント（画面の組み立てだけ）
  reader.py          # 出力ディレクトリの読み込み（Streamlit に依存しない。§4 の規則はすべてここ）
  filters.py         # サイドバーのフィルタの選択肢と適用（Streamlit に依存しない）
  views/
    __init__.py      # 専用ビューの自動登録（§5.3）
    _common.py       # ビューの共通部分（型・描画のヘルパー）
    ic.py
    quantile.py
    ...              # 組み込み metric ごとに1ファイル
  tests/             # reader / filters / views の単体テスト、本体の出力を読む end-to-end テスト
  .streamlit/
    config.toml      # 全インターフェースで待ち受け（CORS / XSRF 保護なし）、利用統計を送らない
```

- **依存**: ルートの `pyproject.toml` の dependency-group `app`（`streamlit`, `plotly`）。
  dashboard 専用の pyproject は作らない。
- **起動**: `uv run --group app streamlit run dashboard/app.py`
  - 任意で `-- <path>` を付けると、パスの入力欄の初期値になる。
  - `streamlit run` は起動したディレクトリによらず、スクリプトの隣の `.streamlit/config.toml` を読む。
    `server.address = "0.0.0.0"` で全インターフェースで待ち受け、`enableCORS` / `enableXsrfProtection` は
    無効にしている（リモートの開発環境やプロキシ越しにブラウザから開けるようにするため）。
    認証はなく、同じネットワークから届く人は誰でも、パスの入力欄からこのマシン上の任意の出力ディレクトリを読める。
    社内のデータを表示するので、信頼できないネットワークで起動しない。手元だけで使うなら
    `--server.address localhost` を付けて起動する。ホスト名・社内パスは書かない。
- **lint / テスト**: 本体のコマンドの対象（`src tests`）には含めず、別に実行する。
  - `uv run ruff check dashboard` / `uv run ruff format dashboard`
  - `uv run --group app pytest dashboard/tests`
  - 本体の `uv run pytest`（`testpaths = ["tests"]`）には影響しない。

## 3. 画面構成

1ページ構成。

### 3.1 サイドバー

1. **パスの入力欄**（テキスト）
   - 出力ディレクトリ（`output.dir`。例: `examples/global/output`）を直接指定する。
     配下の走査や run の選択欄は設けない。
   - 指定したディレクトリに `run_info.json` が無ければ、「`alpha-eval run` の出力ディレクトリ
     （`run_info.json` のあるディレクトリ）を指定してください」と表示し、それ以降は描画しない。
   - `~` は展開する。相対パスは起動したディレクトリ基準。
2. **run の状態**: `finished` / `running` / `aborted` と `created_at`（「最終更新」と表記する。§6）。
3. **再読み込みボタン**: 読み込みのキャッシュを捨てて読み直す。自動更新はしない。
4. **metric の選択**: 表示できる metric の key を選ぶ（表示は `key（name）`。例: `quantile_q10_specific（quantile）`）。
   選んだ metric だけを描画する（Streamlit は操作のたびに全体を再実行するため、タブで全 metric を並べない）。
   実行中の run を再読み込みして metric が増えても、選んでいる metric は変わらない。
5. **フィルタ**: 選んだ metric のテーブルにその列があるときだけ出す。
   - シグナル（`signal`、複数選択。既定は全部）
   - リターン系列（`returns`、単一選択）
   - ホライズン（`horizon`、単一選択）
   - パス・metric を切り替えても選択を引き継ぎ、選択肢にない値だけを外す。そのフィルタを出さない
     metric（例: signal 列のない `category_returns`）を挟んでも選択は残る。
   - シグナルを絞り込んでいない（全選択の）ときは、切り替え先にしかないシグナルも選択に加える。
6. **グラフに描くシグナル（1つ）**: シグナルを1つに絞って描くグラフ（quantile / category_quantile の
   累積リターン）があるときだけ出す（§5.3 の `PICK_SIGNAL_FROM`）。

### 3.2 メイン領域

1. **状態のバナー**（該当するときだけ）
   - `running` / `aborted`: 「表示しているのは書き出し済みの metric だけ。未完了: <pending>」（§6）
   - 失敗した metric がある: metric 名と `status[].error`（最終行）。トレースバック全文（`errors`）は折りたたみで表示。
   - `warnings` がある: 件数と折りたたみの一覧。
2. **選んだ metric のビュー**
   - 組み込み metric は専用ビュー（§5）でグラフを描き、その下に表を出す。
   - 専用ビューのない metric は表だけを出す（§5.4）。
   - `notes`（例: 「t_stat は Newey-West、lag = horizon − 1」）があれば、ビューの上に表示する。
   - 値の意味を変えるパラメータは、ビューの上に小さく表示する（`run_info.config.metrics[].params` に
     書かれているものだけ。例: quantile の `demean: true`、`n_quantiles`、`method`）。
3. **表**: 各テーブルを `st.dataframe` で表示し、CSV のダウンロードボタンを付ける。
   フィルタを適用した後の行を出す。

## 4. 読み込みの規則（`reader.py`）

`run_info.json` を正とし、ディレクトリの中身は信用しない（前回の実行の残りがあるため。§8）。

1. **表示してよい metric**: `run_info.json` の `status` で `status == "ok"` の `metric`（key）だけ。
   - `failed` は表を読まず、バナーにエラーだけを出す。
   - `pending` の key と、`status` に無い key のディレクトリは前回の実行のものなので読まない。
   - metric の種類（専用ビューの選択）は `status[].name` で決める。key ではない
     （`id` を付けると key と name が変わる。例: `quantile_q10_specific` の name は `quantile`）。
2. **テーブルの一覧**: `<run>/<key>/` の中の `*.parquet` / `*.csv` を走査して得る
   （`run_info.json` にテーブル名の一覧はない）。`.tmp-` で始まるファイルは無視する。
3. **形式の選択**: `run_info.config.output.formats` に含まれ、かつファイルが存在する形式だけを候補にし、
   両方あれば parquet を読む（型と index が保たれるため）。
4. **csv の読み方**
   - `encoding="utf-8-sig"`（BOM 付き）。
   - 欠損は空欄だけ（本体の writer は欠損を空欄で書く）。`"NA"` や `"None"` は値として残す
     （pandas の既定では欠損になり、北米の地域コード "NA" のようなカテゴリが消える）。
   - 次元の列は文字列で読む: `date`, `signal`, `returns`, `portfolio`, `a`, `b`, カテゴリの列、
     index の列。指定しないと `date` が整数になり、先頭の 0 が落ちる。
   - カテゴリの列名は `run_info.config.metrics[].params.column`、書かれていなければ `category`
     （本体の既定値をダッシュボード側でも持つことになる。§7）。
   - `horizon`, `quantile`, `lag` は、すべての値が整数に等しいときだけ整数にする（小数や "1M" のような
     値はそのまま。後から追加された metric が同じ列名を別の意味で使うことがある）。
   - `factor_correlation/matrix` は index 付きで書かれているので、先頭の名前のない列を index にする。
5. **parquet** は `pandas.read_parquet` で読む（index が復元される）。型はそのまま使うが、次元の列だけは
   csv と同じく文字列にそろえる（業種コードが整数のままの分類もあるため。欠損は欠損のまま）。
6. **空のテーブル**（列のない空の DataFrame もありうる）は「データなし」と表示する。
   例: `horizons` に 1 が無いと `quantile/cumulative` が空になる。
7. **読まないもの**: `report.xlsx`（実行中は前回のもの）、`by_date/`（トップのテーブルを `date` で
   絞れば同じ。古い日付が残る）、`summary.*`（v1 では使わない）。`output.formats` が xlsx だけの run は
   表示できないので、parquet か csv を加えて再実行するよう案内する。
8. **読み込み中の書き換え**: 読み込みの前後で `run_info.json` の更新時刻とサイズを比べ、変わっていたら
   1回だけ読み直す。ファイルが消えている等の例外は metric 単位で捕まえ、その metric に
   「読み込みに失敗」と表示する（ページ全体を落とさない）。
9. **キャッシュ**: 読み込み結果は (ファイルの絶対パス, 更新時刻, サイズ) をキーにキャッシュする。
   再読み込みボタンでキャッシュを捨てる。

## 5. 表示

### 5.1 共通の描画規則

- グラフは plotly。凡例のクリックで系列を消せる、ホバーで値を出す。
- **欠損**: `connectgaps=False`（plotly の既定）で途切れとして描く。「最新値」を出す場合は、
  最後の行ではなく最後の非欠損の値とその日付を出す。
- **日付の軸**: 文字列の日付キー（8 桁は `%Y%m%d`、6 桁は `%Y%m`）を、**軸の表示にだけ**日付型に
  変換する。絞り込み・結合は文字列のまま行う。
- **日付の意味**: 横軸の日付はシグナルの日付で、値はその日付から h 期先までのリターンで評価したもの。
  ずらして描かない（時点合わせは本体の preprocess の責務）。
- **値の書式**: 生の数値のまま（% 表示はしない。単位の情報が出力に無いため）。
- 線や棒の色は、フィルタで1つに絞られていない次元（主に signal）に割り当てる。
- カテゴリの軸（棒の x 軸、ヒートマップの両軸）は、数値に見える値（業種コード等）でもカテゴリとして
  等間隔に並べる。

### 5.2 組み込み metric の専用ビュー

列名は実際の出力（`examples/japan` で確認）に基づく。

| name | グラフ | 表 |
|---|---|---|
| `ic` | `timeseries` の `ic` の折れ線（x = date、色 = signal） | `summary` |
| `quantile` | `summary` の `arith_mean` の棒（x = portfolio: Q1..Qn, spread、色 = signal）。`cumulative` の `cumulative_return` の折れ線（x = date、色 = portfolio、シグナルはサイドバーで1つ選ぶ） | `summary` |
| `category_ic` | `summary` の `mean_ic` のヒートマップ（行 = カテゴリ、列 = signal） | `summary` |
| `category_quantile` | `neutral_cumulative` の折れ線（色 = portfolio、シグナルはサイドバーで1つ選ぶ）。`summary` の spread 行の `arith_mean` の棒（x = カテゴリ） | `neutral_summary`, `summary` |
| `category_returns` | `cumulative` の `cumulative_return` の折れ線（x = date、色 = カテゴリ） | `summary` |
| `alpha_decay` | `decay` の `mean_ic` と `spread_per_period` の2つの折れ線（x = horizon、色 = signal） | `decay` |
| `autocorr` | `summary` の `acf` の折れ線（x = lag、色 = signal） | `summary` |
| `factor_correlation` | `matrix` のヒートマップ | `pairs` |

注意点（出力の仕様による）:

- `quantile/cumulative`、`category_quantile/*cumulative`、`category_returns/cumulative` は
  h = 1 のときだけ作られ、`horizon` 列が無い。ホライズンのフィルタを無視し、「h = 1」と表記する。
- `quantile/summary` の `t_stat` と `hit_rate` は spread の行にだけ値がある。
- `category_returns` には `signal` 列が無い（シグナルのフィルタを出さない）。
- `category_ic/mean_signal` には `returns` と `horizon` の列が無い。
- `alpha_decay` と `factor_correlation` には時系列のテーブルが無い。
- `autocorr` には `returns` と `horizon` の列が無い。

### 5.3 専用ビューの追加方法

`dashboard/views/<metric の name>.py` を1ファイル置くと、その metric の専用ビューとして自動で登録される
（本体の metrics と同様に、`_` で始まるモジュールは対象外）。モジュールが持つもの:

- `render(tables, ctx) -> list[Chart]`（必須）: フィルタ適用済みのテーブル（テーブル名 -> DataFrame）と
  `ViewContext`（params・カテゴリの列名・選んだホライズン・1つ選んだシグナル）を受け取り、グラフを返す。
  ファイルを読まない（読み込みは `reader.py` に閉じ込める）。必要なテーブルや列がなければ、
  そのグラフを返さない（例外にしない）。描画のヘルパーは `views/_common.py`。
- `TABLES`（任意）: グラフの下に開いた状態で出す表。それ以外の表は折りたたむ。
- `IGNORE_FILTERS`（任意）: このビューでは出さないフィルタの列（例: x 軸が horizon の
  `alpha_decay` は `{"horizon"}`）。
- `PICK_SIGNAL_FROM`（任意）: グラフに描くシグナルを1つ選ばせるときの、選択肢を取るテーブル名。
  サイドバーに選択欄が出て、選んだシグナルが `ctx.signal` に入る（例: quantile は `"cumulative"`）。

### 5.4 専用ビューのない metric

本体の `metrics/` に後から追加された metric など。グラフは描かず、テーブルの一覧を表示する
（§3.2 の表と同じ。フィルタは列があれば効く）。グラフが欲しくなったら §5.3 で専用ビューを足す。

## 6. 実行中・中断した run

- `running` / `aborted` の run も開ける。表示するのは `status` が `ok` の metric だけで、
  バナーに `pending` を出す（§3.2）。
- 自動更新はしない。再読み込みボタンで読み直す。
- `created_at` は**最終更新時刻**であって開始時刻ではない（metric が終わるたびに書き換わる）。
  `running` のまま更新が長時間ない run は強制終了の可能性があるが、出力からは判別できないので、
  「最終更新から N 分」とだけ表示する（判定はしない）。

## 7. 本体の出力形式への依存

ダッシュボードはパッケージを import しない代わりに、次の出力仕様に依存する。本体側でこれらを
変えたら、`dashboard/reader.py` とこの節も直す。

- ファイル配置: `<dir>/run_info.json`、`<dir>/<key>/<table>.{parquet,csv}`、一時ファイル `.tmp-*`
  （`report/writers.py`）
- `run_info.json` のキー: `state`, `pending`, `status[].{metric,name,status,error}`, `errors`,
  `warnings`, `notes`, `config.output.formats`, `config.metrics[].params`, `created_at`
- csv の形式: BOM 付き UTF-8、RangeIndex 以外の index は列として書く
- 各組み込み metric のテーブル名と列名（§5.2）、カテゴリの列名の既定値 `category`

気づかないうちに壊れるのを防ぐため、テストに「本体の `evaluate()` で合成データを評価して書き出し、
それを `reader.py` で読んで全組み込み metric の専用ビューが例外なく描ける」ものを1本入れる
（このテストに限り、パッケージを import してよい）。

## 8. 出力側を変えないことによる既知の制約

- **形式の判別**: Python API で `report.save(formats=...)` を使い、config と違う形式で書いた run では、
  `config.output.formats` が実際の形式と一致しない。前回の実行の別形式のファイルを読む可能性がある。
  CLI（`alpha-eval run`）で書いた run では起きない。
- **config の検証エラーで止まった実行**は `run_info.json` を書かないので、前回の結果がそのまま表示される。
- **`running` のまま止まった run** と実行中の run は区別できない（§6）。
- **params の既定値**: `run_info.json` の params はユーザーが書いた分だけなので、書かれていない
  パラメータの値（例: `n_quantiles` の既定 5）は表示できない。

これらを解消するには `run_info.json` に「書き出した形式とテーブルの一覧」「開始時刻・PID」
「既定値を補った params」を追加する必要がある（本体側の変更。今回は対象外）。

## 9. スコープ外（v1）

- 評価の実行、config の編集、出力ディレクトリへの書き込み
- 表示側での新しい計算（累積 IC、ローリング、ドローダウン、期間を絞った t 値など）
- 配下のディレクトリを走査した run の一覧、複数の run の比較・重ね描き
- 日付断面（`by_date`）の専用画面、期間スライダー
- 全 metric の要約（`summary.*`）の一覧画面、シグナルのスコアカード
- 認証・サーバーへのホスティング・HTML への書き出し
