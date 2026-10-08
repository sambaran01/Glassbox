import pytest

from glassbox.core.errors import (
    DataError,
    DependencyMissingError,
    DiskFullError,
    FailureReason,
    GlassboxError,
    InvalidConfigError,
    JobTimeoutError,
    MemoryLimitError,
    TrainerError,
)


@pytest.mark.parametrize(
    ("error_type", "reason"),
    [
        (MemoryLimitError, FailureReason.MEMORY_LIMIT),
        (JobTimeoutError, FailureReason.TIMEOUT),
        (DiskFullError, FailureReason.DISK_FULL),
        (InvalidConfigError, FailureReason.INVALID_CONFIG),
        (DataError, FailureReason.DATA_ERROR),
        (TrainerError, FailureReason.TRAINER_ERROR),
        (DependencyMissingError, FailureReason.DEPENDENCY_MISSING),
    ],
)
def test_error_reason(error_type: type[GlassboxError], reason: FailureReason) -> None:
    error = error_type("failure")
    assert error.reason is reason
    assert str(error) == "failure"
