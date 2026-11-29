# eda のひな形

`loop.py` の `Eda.loop()` は毎周 `observe()` → `generate()` → `validate()` → `execute()` の順に呼びます。エージェントを作るときは `observe.py`、`tools/`、`instruction.md` を編集します。モデル、Tool 一覧、観測関数、固定指示は `Eda` の初期化時に渡します。

| ファイル | 役割 |
| --- | --- |
| `observe.py` | 毎周 `tree workdir` の標準出力を取得する |
| `loop.py` | OpenAI Structured Outputs による生成、独立した検証、Tool の実行、監査ログの保存 |
| `view_agent.py` | Tool カードと最新の監査ログを表示する Tkinter GUI |
| `tools/hello.py`、`tools/bye.py` | `name` と `style` を受け取るコンソール表示 Tool。起動時に自動検出する |
| `tools/tool_schema.md` | Tool ファイルの形式と作成例 |
| `instruction.md` | 観測情報から Tool を選ぶための固定指示 |
| `workdir/`、`audit/` | 観測する WORKDESK と、周ごとの実行記録 |

## 起動

Windows、Linux / WSL で Python 3.10 以降が必要です。ツリー表示は Python 標準ライブラリで作成します。

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
cp .env.example .env
```

`.env` の `OPENAI_API_KEY` にキーを入力します。モデルを変更する場合は `EDA_MODEL` に Structured Outputs 対応モデルを指定します。

```bash
python3 loop.py --once
```

`workdir/` が空なら `hello eda` と表示します。直下に `bye.txt` を置くと `bye eda!` と表示します。

```bash
touch workdir/bye.txt
python3 loop.py --once
```

各周の末尾で 2 秒待機します。`--once` は初回の待機後に終了し、連続実行は待機後に観測し直します。Ctrl+C で連続実行を終了できます。`audit/` に毎周 1 件の `.json` ファイルが蓄積されます。各ファイルには開始・終了時刻、取得できたアクション、実行結果またはエラーが残ります。

別の PowerShell から `python .\view_agent.py` を実行すると、Tool カードを表示する GUI を開けます。GUI は最新ログを 0.5 秒ごとに確認し、対応中の Tool を濃い青、直近に実行が完了した Tool を淡い青で表示します。エラー時はエラーカードが強調されます。呼び出しカードでは、現地時刻、引数、結果、所要時間、観測ツリーを確認できます。Ctrl＋プラス・マイナスで拡大縮小し、Ctrl＋0 で標準倍率に戻ります。

## エージェントごとの変更

- `observe.py` の `observe()` で取得するデータを変更できます。観測は文字列か JSON に変換できる辞書を返してください。
- Tool ごとに `tools/` に Python ファイルを一つ作り、`tools/tool_schema.md` の形式に沿って `TOOL` を公開します。起動時に自動検出されるため、一覧への追記は不要です。
- `ArgumentSchema.schema` に OpenAI の構造化出力に対応するオブジェクトスキーマを指定します。共通の `validate()` は、登録された Tool のスキーマで必須項目、追加項目、型、`enum` を検証します。例の `style` は `plain` と `emphatic` のいずれかです。
- Tool 固有の値の範囲、引数の組み合わせ、環境条件は `ArgumentSchema.check` に記述します。例では各 Tool が `name` の長さと表示可能な文字を確認します。条件違反は `ValueError` で通知します。`handler` は検証済み引数をキーワードで受け取り、JSON にできる実行結果を返します。
