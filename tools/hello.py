from loop import ArgumentSchema, Tool, object_schema


STYLE_SUFFIX = {"plain": "", "emphatic": "!"}


def check_name(args: dict) -> None:
    name = args["name"]
    if not (1 <= len(name) <= 80 and name.strip() and name.isprintable()):
        raise ValueError("name must be 1 to 80 printable characters and contain non-whitespace")


def hello(name: str, style: str) -> str:
    message = f"hello {name}{STYLE_SUFFIX[style]}"
    print(message, flush=True)
    return message


TOOL = Tool(
    name="hello",
    description="名前を添えて hello とコンソールに表示する。",
    arguments=ArgumentSchema(
        schema=object_schema(
            name={"type": "string", "description": "1〜80 文字の表示名"},
            style={"type": "string", "enum": list(STYLE_SUFFIX), "description": "emphatic は感嘆符付き"},
        ),
        check=check_name,
    ),
    handler=hello,
)
