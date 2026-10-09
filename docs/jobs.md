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
## Job execution

M1 runs generated training programs with `orchestration.runner.run_subprocess`.
The portable watchdog samples RSS for the child and its recursive descendants
every 100 ms by default (configurable for direct runner callers) and terminates
the process tree at 85% of the supplied memory budget. The run result records
the maximum sampled overshoot above that threshold and per-progress-stage RSS.
It also enforces the time limit, captures bounded stdout/stderr tails,
and parses JSON progress lines. Exit codes 1, 2, 3 and 4 map to trainer,
configuration, data-hash and repeated-test-evaluation failures respectively.
Thread environment variables are set from the explicit `ResourceBudget`.

The portable runner does not yet enforce network isolation or OS resource limits
(rlimits/job objects). Those controls remain a security limitation.
