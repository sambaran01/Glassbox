import io
import json

import pytest

from glassbox.core.logging import configure_logging


def test_json_logging_and_level() -> None:
    output = io.StringIO()
    logger = configure_logging("WARNING", stream=output)
    logger.info("hidden")
    logger.warning("visible", job_id="job-1")
    record = json.loads(output.getvalue())
    assert record["event"] == "visible"
    assert record["job_id"] == "job-1"
    assert record["level"] == "warning"


def test_unknown_level_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown logging level"):
        configure_logging("verbose")
