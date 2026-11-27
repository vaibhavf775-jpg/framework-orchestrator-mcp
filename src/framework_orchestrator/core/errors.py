"""Exception carrying a structured error code, converted to ErrorResult at the core boundary."""

from framework_orchestrator.core.models import ErrorDetail, ErrorResult


class ToolError(Exception):
    """A refused or failed operation. `code` is the structured error code (e.g. OUTSIDE_ROOT)."""

    def __init__(self, code: str, message: str, file: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.file = file

    def detail(self) -> ErrorDetail:
        return ErrorDetail(file=self.file, message=self.message, code=self.code)

    def to_result(self) -> ErrorResult:
        return ErrorResult(errors=[self.detail()])
