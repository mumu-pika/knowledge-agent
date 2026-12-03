"""Generate checked TypeScript response types from FastAPI's Pydantic contracts."""

import argparse
import types
from pathlib import Path
from typing import Literal, Union, get_args, get_origin

from pydantic import BaseModel

from app.api.contracts import (
    AnswerResponse,
    CitationSummary,
    ConversationResponse,
    FeedbackResponse,
    MessageResponse,
    SourceResponse,
)

CONTRACTS = (CitationSummary, AnswerResponse, ConversationResponse,
             MessageResponse, SourceResponse, FeedbackResponse)
TARGET = (Path(__file__).resolve().parents[2]
          / "frontend/packages/api-client/src/contracts.ts")


def ts_type(annotation) -> str:
    origin = get_origin(annotation)
    if origin is Literal:
        return " | ".join(f'"{value}"' for value in get_args(annotation))
    if origin is list:
        return f"{ts_type(get_args(annotation)[0])}[]"
    if origin in (Union, types.UnionType):
        return " | ".join(ts_type(value) for value in get_args(annotation))
    if annotation in (str, int, float, bool, type(None)):
        return {str: "string", int: "number", float: "number",
                bool: "boolean", type(None): "null"}[annotation]
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation.__name__
    raise TypeError(f"unsupported contract type: {annotation}")


def generate() -> str:
    lines = ["// Generated from backend/app/api/contracts.py. Do not edit by hand.", ""]
    for model in CONTRACTS:
        lines.append(f"export type {model.__name__} = {{")
        for name, field in model.model_fields.items():
            optional = "" if field.is_required() else "?"
            lines.append(f"  {name}{optional}: {ts_type(field.annotation)};")
        lines.extend(["};", ""])
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = generate()
    if args.check:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != content:
            raise SystemExit("frontend contracts differ; regenerate with this script")
    else:
        TARGET.write_text(content, encoding="utf-8")
