"""Structured error models shared by every tool result."""

from typing import Literal

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """One structured error. `file` is relative to the root it refers to."""

    file: str | None = None
    line: int | None = None
    message: str
    code: str


class ErrorResult(BaseModel):
    status: Literal["error"] = "error"
    errors: list[ErrorDetail]
