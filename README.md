# fds_work

卒業論文の FDS 計算のための作業一式です。

- `src/fds_analysis/` : FDS の結果を図・動画にする解析パッケージ（Python）
- `cases/` : 卒論の本計算 case00〜04 の入力ファイル（`.fds`）と実行スクリプト（`run.sh`）
- `tools/gen_cases.py` : 本計算の `.fds` と `run.sh` を 1 か所の定義から作るスクリプト
- `tools/thesis_figures.py` : ケースを比べる図を作るスクリプト
- `tests/` : 解析パッケージのテスト

計算結果はこのリポジトリには入っていません。各自が自分の PC で計算します。
詳しい使い方は、別に配布する次の 2 つの PDF を見てください。

- 「FDS と Smokeview のインストール手順（WSL2 Ubuntu）」
- 「FDS 解析パッケージ fds_analysis 利用マニュアル」

## 最初の準備

WSL2 の Ubuntu のターミナルで、ホームフォルダに取ってきます（`<URL>` は指導教員から聞いてください）。

```bash
cd ~
git clone <URL> fds_work
cd fds_work
```

解析パッケージを、このフォルダの venv に入れます（Python 3.12 以上）。

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest tests        # テストがすべて通れば準備完了
```

`-e` で入れているので、`git pull` でパッケージが更新されたら、そのまま新しい版が使われます。
依存するパッケージが増えたときだけ、上の `pip install` をもう一度実行します。

## 計算する

```bash
cd cases/case00_box
bash run.sh                 # FDS を MPI で実行（終わるまでターミナルを閉じない）
```

計算の結果はケースのフォルダに書き込まれますが、git には入りません（`.gitignore` で除いています）。

## 解析する

`fds_work/` で:

```bash
.venv/bin/python -m fds_analysis quicklook cases/case00_box          # 量ごと・断面ごとの図 + 数値のまとめ
.venv/bin/python -m fds_analysis report cases/case00_box             # + 開口の流れなどの解析
.venv/bin/python -m fds_analysis animate cases/case00_box --list     # 作れるアニメーションの一覧
.venv/bin/python -m fds_analysis animate cases/case00_box            # すべて MP4 に
.venv/bin/python -m fds_analysis --help
```

図と動画は `cases/case00_box/figures/` にできます。設定ファイルは要りません。必要な情報はすべて
`.fds` と FDS の出力から読みます。変えたいときだけ引数で指定します。

| 引数 | 意味 |
|---|---|
| `--chid X` | 同じフォルダに `.fds` が複数あるとき、解析する計算を選ぶ |
| `--name "..."` | ケース名（既定は `&HEAD TITLE`） |
| `--t-avg T0 T1` | 平均をとる時間帯 [s]（既定は計算時間の後半） |
| `--out-dir D` | 出力先（既定はケースフォルダの `figures/`） |
| `--t T0 T1`, `--dt`, `--fps` | animate の表示時間帯、コマ間隔、再生速度 |

3D の煙の動画（`smoke3d`）には Smokeview が必要で、作っている間は Smokeview のウィンドウが開きます。

ケースを比べる図（box と廊下 3 ケース）は、4 ケースの計算が済んでから:

```bash
.venv/bin/python tools/thesis_figures.py --t-avg 250 300     # 図は cases/thesis_figures/ に
```

## ケースの設定を変えるとき

`.fds` を直接直さず、`tools/gen_cases.py` を直してから作り直します（5 ケースで設定がずれないように）。

```bash
.venv/bin/python tools/gen_cases.py cases
```

直したら `git diff` で、変わったところを確かめてください。

## git の使い方（最低限）

```bash
git pull                     # 指導教員の更新を取り込む
git status                   # 自分が変えたファイルを見る
git diff                     # 変えた中身を見る
```
