from fastapi import APIRouter, Request

from ..schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
def live() -> HealthResponse:
    return HealthResponse(status="ok", service="selin-api")


@router.get("/health/ready", response_model=HealthResponse)
def ready(request: Request) -> HealthResponse:
    repository = getattr(request.app.state, "repository", None)
    if repository is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Persistence service is not ready.")
    try:
        with repository._lock:
            repository._connection.execute("SELECT 1").fetchone()
    except Exception:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Persistence service is not ready.")
    return HealthResponse(status="ok", service="selin-api")
