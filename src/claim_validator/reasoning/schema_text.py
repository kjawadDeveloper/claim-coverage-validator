"""Compact, readable text for the classes a model must answer with.

The same classes validate the model's answer, so the meaning of each field and enum value is
written once, in the class, and the prompt is generated from it.
"""

import enum
import textwrap
import types
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo

_INDENT = "  "


def describe_schema(model: type[BaseModel], field_name: str = "result") -> str:
    enums, models = collect_classes(model)
    parts = [
        f'The value of "{field_name}" is one JSON object of type {model.__name__}. A field marked '
        "with ? may be left out."
    ]
    parts += [_describe_enum(e) for e in enums.values()]
    parts += [_describe_model(m) for m in models.values()]
    return "\n\n".join(parts)


def collect_classes(
    model: type[BaseModel],
) -> tuple[dict[str, type[enum.Enum]], dict[str, type[BaseModel]]]:
    """Every enum and class the answer uses, the classes with leaves first."""
    enums: dict[str, type[enum.Enum]] = {}
    models: dict[str, type[BaseModel]] = {}
    _collect(model, enums, models)
    return enums, models


def _collect(
    model: type[BaseModel], enums: dict[str, type[enum.Enum]], models: dict[str, type[BaseModel]]
) -> None:
    for info in model.model_fields.values():
        for inner in _leaf_types(info.annotation):
            if isinstance(inner, type) and issubclass(inner, enum.Enum):
                enums.setdefault(inner.__name__, inner)
            elif isinstance(inner, type) and issubclass(inner, BaseModel):
                _collect(inner, enums, models)
    models.setdefault(model.__name__, model)
    models[model.__name__] = models.pop(model.__name__)


def _leaf_types(annotation: Any) -> list[Any]:
    args = get_args(annotation)
    if get_origin(annotation) is Literal or not args:
        return [annotation]
    return [leaf for arg in args for leaf in _leaf_types(arg)]


def _type_name(annotation: Any) -> str:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin in (Union, types.UnionType):
        names = [_type_name(arg) for arg in args if arg is not type(None)]
        return " | ".join([*names, "null"] if len(names) < len(args) else names)
    if origin is Literal:
        return " | ".join(f'"{arg}"' for arg in args)
    if origin is list:
        return f"list[{_type_name(args[0])}]"
    if origin is dict:
        return f"dict[{_type_name(args[0])}, {_type_name(args[1])}]"
    return getattr(annotation, "__name__", str(annotation))


def _describe_enum(enum_type: type[enum.Enum]) -> str:
    lines = [f"{enum_type.__name__}: use exactly one of these values."]
    for member in enum_type:
        description = getattr(member, "description", "")
        lines.append(f"{_INDENT}{member.value}: {description}".rstrip(": "))
    return "\n".join(lines)


def _describe_model(model: type[BaseModel]) -> str:
    lines = [f"{model.__name__}:"]
    for name, info in model.model_fields.items():
        lines.append(f"{_INDENT}{name}{_marker(info)}: {_type_name(info.annotation)}")
        if info.description:
            lines += _wrapped(" ".join(info.description.split()), _INDENT * 3)
    return "\n".join(lines)


def _marker(info: FieldInfo) -> str:
    return "" if info.is_required() else "?"


def _wrapped(text: str, indent: str) -> list[str]:
    return textwrap.wrap(text, width=100, initial_indent=indent, subsequent_indent=indent)
