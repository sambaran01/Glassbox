"""Typed failures shared across jobs and core operations."""

from enum import StrEnum


class FailureReason(StrEnum):
    """Stable failure categories persisted in job results."""

    MEMORY_LIMIT = "MEMORY_LIMIT"
    TIMEOUT = "TIMEOUT"
    DISK_FULL = "DISK_FULL"
    INVALID_CONFIG = "INVALID_CONFIG"
    DATA_ERROR = "DATA_ERROR"
    TRAINER_ERROR = "TRAINER_ERROR"
    DEPENDENCY_MISSING = "DEPENDENCY_MISSING"
    INVALID_COLUMN = "INVALID_COLUMN"
    MISSING_FILE = "MISSING_FILE"
    DUCKDB_FAILURE = "DUCKDB_FAILURE"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"
    CANCELLED = "CANCELLED"


class GlassboxError(Exception):
    """Base exception carrying a stable failure reason."""

    def __init__(self, reason: FailureReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class MemoryLimitError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.MEMORY_LIMIT, message)


class JobTimeoutError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.TIMEOUT, message)


class DiskFullError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.DISK_FULL, message)


class InvalidConfigError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.INVALID_CONFIG, message)


class DataError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.DATA_ERROR, message)


class TrainerError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.TRAINER_ERROR, message)


class DependencyMissingError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.DEPENDENCY_MISSING, message)


class InvalidColumnError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.INVALID_COLUMN, message)


class MissingFileError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.MISSING_FILE, message)


class DuckDBFailureError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.DUCKDB_FAILURE, message)


class UnsupportedOperationError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.UNSUPPORTED_OPERATION, message)


class ResourceEstimateError(GlassboxError):
    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.MEMORY_LIMIT, message)


class DatasetPrefixError(GlassboxError):
    """A dataset hash prefix is invalid, unknown, or ambiguous."""

    def __init__(self, message: str) -> None:
        super().__init__(FailureReason.DATA_ERROR, message)
