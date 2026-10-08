# HTTP API (milestone M6)

FastAPI + Uvicorn. The API only creates jobs and reads results; it never computes inside a request. Previews are capped at 100 rows; charts use binned or sampled data.

```text
POST /api/v1/datasets                    upload + register (streamed, size-limited)
GET  /api/v1/datasets/{id}/profile
POST /api/v1/datasets/{id}/eda           -> job
GET  /api/v1/datasets/{id}/ledger
POST /api/v1/experiments                 -> job
GET  /api/v1/experiments/{id}/runs
GET  /api/v1/experiments/{id}/compare?metric=f1
GET  /api/v1/experiments/{id}/artifact   signed download
GET  /api/v1/jobs/{id}/events            SSE progress
```

Authentication, per-user ownership and signed download URLs arrive with the service layer. Request and response models are Pydantic schemas shared with the core where possible.
