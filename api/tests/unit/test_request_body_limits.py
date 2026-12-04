"""Exercise the transport byte budget before a parser receives an oversized payload."""

from coyote_api.app.body_limits import RequestBodyLimit
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient


def test_native_request_budgets_for_declared_and_streamed_bodies():
    app = FastAPI(root_path="/center")
    app.add_middleware(RequestBodyLimit, ordinary=4, ingest=8)
    processed = []

    @app.post("/ordinary")
    @app.post("/api/v1/internal/ingest/collection")
    async def consume(request: Request):
        value = await request.body()
        processed.append(value)
        return len(value)

    with TestClient(app) as client:
        for path, limit in (("/ordinary", 4), ("/api/v1/internal/ingest/collection", 8)):
            assert client.post("/center" + path, content=b"x" * limit).json() == limit
            rejected = client.post("/center" + path, content=b"x" * (limit + 1))
            assert rejected.status_code == 413
            assert client.post(path, content=iter([b"x" * limit, b"y"])).status_code == 413
            assert (
                client.post(
                    path, content=b"x" * (limit + 1), headers={"content-length": "1"}
                ).status_code
                == 413
            )
        assert processed == [b"xxxx", b"xxxxxxxx"]
