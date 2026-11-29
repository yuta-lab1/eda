# Tool ファイルの形式

`loop.py` は `tools/` 直下の各 `*.py` を起動時に読み込みます。`__init__.py` とシンボリックリンクは対象外です。各ファイルは副作用のない定義を行い、`loop.py` から `Tool`、`ArgumentSchema`、`object_schema` を読み込み、`TOOL` という名前で `Tool` インスタンスを公開してください。

```python
from loop import ArgumentSchema, Tool, object_schema


def check_arguments(args: dict) -> None:
    value = args["value"]
    if not 1 <= value <= 10:
        raise ValueError("value must be between 1 and 10")


def run(value: int) -> dict:
    return {"value": value}


TOOL = Tool(
    name="example",
    description="1 から 10 の値を処理する。",
    arguments=ArgumentSchema(
        schema=object_schema(value={"type": "integer", "minimum": 1, "maximum": 10}),
        check=check_arguments,
    ),
    handler=run,
)
```

`Tool` は `name`、`description`、`arguments`、`handler` を持ちます。`ArgumentSchema.schema` には追加プロパティを拒否する JSON Schema の object を指定します。`ArgumentSchema.check` には値の範囲、引数の組み合わせ、実行時の環境条件を記述します。検証に失敗するときは `ValueError` を送出してください。ハンドラーはスキーマで定義した引数名のキーワード引数を受け取り、JSON にできる結果を返します。

Tool ファイルのトップレベルでは Tool の定義だけを行ってください。ファイルは `loop.py` の読み込み時に実行されるため、外部への書き込みやコマンド実行などはハンドラー内に置き、検証後の呼び出しまで実行しないでください。
