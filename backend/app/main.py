import json
import re

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings


class _UploadTooLarge(Exception):
    pass


class ProjectArchiveSizeLimitMiddleware:
    def __init__(self, app, max_bytes: int, api_prefix: str) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.path_pattern = re.compile(
            rf"^{re.escape(api_prefix)}/projects/[0-9a-fA-F-]+/reviews$"
        )

    async def __call__(self, scope, receive, send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or not self.path_pattern.fullmatch(scope["path"])
        ):
            await self.app(scope, receive, send)
            return

        received = 0
        response_started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _UploadTooLarge
            return message

        async def track_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, track_send)
        except _UploadTooLarge:
            if response_started:
                return
            body = json.dumps({"detail": "Project archive request exceeds the 25 MB upload limit"}).encode()
            headers = [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ]
            request_headers = dict(scope.get("headers", []))
            origin = request_headers.get(b"origin", b"").decode("latin-1")
            if origin in settings.cors_origins_list:
                headers.extend(
                    [
                        (b"access-control-allow-origin", origin.encode("latin-1")),
                        (b"access-control-allow-credentials", b"true"),
                        (b"vary", b"Origin"),
                    ]
                )
            await send({"type": "http.response.start", "status": 413, "headers": headers})
            await send({"type": "http.response.body", "body": body})


app = FastAPI(title=settings.PROJECT_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    ProjectArchiveSizeLimitMiddleware,
    max_bytes=settings.MAX_PROJECT_ARCHIVE_BYTES + 64 * 1024,
    api_prefix=settings.API_V1_PREFIX,
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
