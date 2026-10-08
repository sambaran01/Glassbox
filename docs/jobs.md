# Job Execution

```text
CLI or API -> JobQueue.submit() -> Runner -> subprocess(python -m glassbox.worker <job>)
                                     |-> heartbeat + progress to MetadataStore
                                     |-> watchdog (RSS, wall time)
                                     -> result URI + final state
```

## States

QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED, TIMED_OUT.

## Typed failure reasons

`MEMORY_LIMIT`, `TIMEOUT`, `DISK_FULL`, `INVALID_CONFIG`, `DATA_ERROR`, `TRAINER_ERROR`, `DEPENDENCY_MISSING`.

## Rules

- One heavy job at a time locally (`max_concurrent_jobs = 1`).
- The watchdog samples RSS with `psutil` and kills at 85% of the memory limit.
- Retries only for transient reasons.
- Progress and ETA stream to the CLI (and SSE in the API).
- Temp files are cleaned in `finally` blocks.
- The API never runs computation inside a request.

## Evolution

SQLite queue and subprocess runner now; Redis/RQ or SQS and containerized workers later, behind the same `JobQueue` interface. In AWS the same worker entrypoint runs as an ECS/Fargate task.
