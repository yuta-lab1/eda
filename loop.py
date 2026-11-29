import argparse
import importlib.util
import json
import math
import os
import sys
import tempfile
import time
from dataclasses import dataclass
from collections.abc import Callable, Iterable
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from dotenv import dotenv_values
from jsonschema import Draft202012Validator, ValidationError
from openai import APIError, OpenAI

from observe import observe


def object_schema(**properties) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


@dataclass(frozen=True)
class ArgumentSchema:
    schema: dict
    check: Callable[[dict], None] | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    arguments: ArgumentSchema
    handler: Callable[..., Any]


def load_tools(directory: Path) -> tuple[Tool, ...]:
    if __name__ == "__main__":
        sys.modules["loop"] = sys.modules["__main__"]
    tools = []
    for path in sorted(directory.glob("*.py")):
        if path.name == "__init__.py" or path.is_symlink():
            continue
        module_name = f"eda_tool_{path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ValueError(f"could not load tool module {path.name}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
            tool = module.TOOL
        except Exception as error:
            raise ValueError(f"invalid tool module {path.name}: {type(error).__name__}") from error
        if not isinstance(tool, Tool):
            raise TypeError(f"{path.name} must export TOOL as a Tool instance")
        tools.append(tool)
    return tuple(tools)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AuditLog:
    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.directory.is_symlink():
            raise ValueError("audit directory must not be a symlink")

    def new_record(self) -> Path:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        return self.directory / f"{timestamp}-{uuid4().hex}.json"

    def save(self, path: Path, record: dict) -> None:
        payload = json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        encoded = payload.encode("utf-8", errors="backslashreplace")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(encoded)
            for attempt in range(5):
                try:
                    os.replace(temporary, path)
                    return
                except PermissionError:
                    if attempt < 4:
                        time.sleep(0.1 * (attempt + 1))
                        continue

            # Windows sync clients may briefly lock an existing audit file.
            # Retry by writing that unique per-loop file directly.
            for attempt in range(5):
                try:
                    with path.open("wb") as stream:
                        stream.write(encoded)
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.1 * (attempt + 1))
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


class GenerationError(Exception):
    pass


class RejectedAction(Exception):
    pass


def unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite JSON number")
    return number


class Eda:
    def __init__(
        self,
        *,
        client: OpenAI,
        model: str,
        instruction: str,
        tools: Iterable[Tool],
        observation_source: Callable[[], str | dict],
        audit: AuditLog,
    ):
        self.client = client
        self.model = model
        self.observe = observation_source
        self.audit = audit
        self.tools: dict[str, Tool] = {}
        self.validators: dict[str, Draft202012Validator] = {}
        definitions = []
        for tool in tools:
            if not tool.name or tool.name in self.tools:
                raise ValueError("tool names must be non-empty and unique")
            schema = deepcopy(tool.arguments.schema)
            Draft202012Validator.check_schema(schema)
            self.tools[tool.name] = tool
            self.validators[tool.name] = Draft202012Validator(
                schema, format_checker=Draft202012Validator.FORMAT_CHECKER
            )
            definitions.append({"name": tool.name, "description": tool.description, "arguments": schema})
        if not definitions:
            raise ValueError("at least one tool is required")

        args_schemas = []
        for definition in definitions:
            if definition["arguments"] not in args_schemas:
                args_schemas.append(definition["arguments"])
        self.response_schema = object_schema(
            tool={"type": "string", "enum": list(self.tools)},
            args=args_schemas[0] if len(args_schemas) == 1 else {"anyOf": args_schemas},
        )
        self.instructions = f"{instruction}\n\nTool 定義\n{json.dumps(definitions, ensure_ascii=False)}"

    def generate(self, observation: str | dict) -> str:
        try:
            observed_input = observation if isinstance(observation, str) else json.dumps(
                observation, ensure_ascii=False, allow_nan=False
            )
            observed_input = observed_input.encode("utf-8", errors="backslashreplace").decode("utf-8")
        except (TypeError, ValueError, RecursionError) as error:
            raise GenerationError("observation must be JSON serializable") from error
        try:
            response = self.client.responses.create(
                model=self.model,
                instructions=self.instructions,
                input=observed_input,
                text={"format": {
                    "type": "json_schema",
                    "name": "eda_action",
                    "strict": True,
                    "schema": self.response_schema,
                }},
                store=False,
            )
        except APIError as error:
            raise GenerationError(type(error).__name__) from error

        if response.status != "completed":
            raise GenerationError(f"response status: {response.status}")
        for item in response.output:
            if item.type == "message" and any(part.type == "refusal" for part in item.content):
                raise GenerationError("model refused to generate an action")
        if not response.output_text:
            raise GenerationError("no action was generated")
        return response.output_text

    def validate(self, response: str) -> tuple[Tool, dict]:
        try:
            action = json.loads(
                response,
                object_pairs_hook=unique_object,
                parse_float=finite_float,
                parse_constant=finite_float,
            )
        except (TypeError, ValueError, RecursionError) as error:
            raise RejectedAction("response must be valid JSON with unique keys") from error
        if not isinstance(action, dict) or action.keys() != {"tool", "args"}:
            raise RejectedAction("response must contain exactly 'tool' and 'args'")

        name = action["tool"]
        if not isinstance(name, str) or name not in self.tools:
            raise RejectedAction("tool is not registered")
        args = action["args"]
        if not isinstance(args, dict):
            raise RejectedAction("args must be an object")
        tool = self.tools[name]
        try:
            self.validators[name].validate(args)
            if tool.arguments.check is not None:
                tool.arguments.check(args)
        except ValidationError as error:
            field = ".".join(map(str, error.absolute_path)) or "args"
            raise RejectedAction(f"{field}: {error.validator} constraint failed") from error
        except (ValueError, OSError) as error:
            raise RejectedAction(str(error)) from error
        return tool, args

    @staticmethod
    def execute(action: tuple[Tool, dict]):
        tool, args = action
        return tool.handler(**args)

    def loop(self, *, once: bool = False) -> dict:
        while True:
            try:
                path = self.audit.new_record()
                record = {"started_at": utc_now()}
                try:
                    observation = self.observe()
                    record["observation"] = observation
                    response = self.generate(observation)
                    record["response"] = response
                    action = self.validate(response)
                except GenerationError as error:
                    record.update(status="generation_error", error=str(error))
                except RejectedAction as error:
                    record.update(status="rejected", error=str(error))
                except Exception as error:
                    record.update(status="loop_error", error=f"{type(error).__name__}: {error}")
                else:
                    tool, args = action
                    record.update(status="validated", response={"tool": tool.name, "args": args})
                    self.audit.save(path, record)
                    try:
                        result = self.execute(action)
                        json.dumps(result, allow_nan=False)
                    except Exception as error:
                        record.update(status="execution_error", error=f"{type(error).__name__}: {error}")
                    else:
                        record.update(status="executed", result=result)

                record["finished_at"] = utc_now()
                self.audit.save(path, record)
                if once:
                    return record
            finally:
                time.sleep(2)


def main() -> int:
    parser = argparse.ArgumentParser(description="eda の共通ループを実行する")
    parser.add_argument("--once", action="store_true", help="1 周で終了する")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    env_file = root / ".env"
    if not env_file.is_file():
        parser.error(".env.example を .env にコピーして設定してください")
    config = dotenv_values(env_file, interpolate=False, encoding="utf-8-sig")
    model = (config.get("EDA_MODEL") or "").strip()
    api_key = (config.get("OPENAI_API_KEY") or "").strip()
    if not model:
        parser.error(".env に EDA_MODEL を設定してください")
    if not api_key:
        parser.error(".env に OPENAI_API_KEY を設定してください")

    workdesk = root / "workdir"
    workdesk.mkdir(exist_ok=True)
    audit = AuditLog(root / "audit")
    with OpenAI(api_key=api_key, timeout=30.0, max_retries=0) as client:
        eda = Eda(
            client=client,
            model=model,
            instruction=(root / "instruction.md").read_text(encoding="utf-8"),
            tools=load_tools(root / "tools"),
            observation_source=lambda: observe(workdesk),
            audit=audit,
        )
        try:
            record = eda.loop(once=args.once)
        except KeyboardInterrupt:
            return 130
    if record["status"] != "executed":
        print(f"{record['status']}: {record['error']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
