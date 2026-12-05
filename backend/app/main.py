from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles

from app.api import account, companies, jobs, prompts, schedules
from app.config import settings

app = FastAPI(title="Job hunter", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    https_only=True,  # browsers also accept this on http://localhost
    same_site="strict",
    max_age=30 * 24 * 3600,
)
for module in (account, jobs, prompts, schedules, companies):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
def health() -> str:
    return "ok"


class ReactApp(StaticFiles):
    """Serves the built frontend. Its page addresses, like /jobs/5, all load index.html."""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as e:
            if e.status_code != 404 or path.startswith("api/"):
                raise
            return await super().get_response("index.html", scope)


static = Path(__file__).parent.parent / "static"
if static.is_dir():
    app.mount("/", ReactApp(directory=static, html=True))
