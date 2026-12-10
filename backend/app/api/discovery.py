from fastapi import APIRouter

from app.models.schemas import (
    DiscoveryCandidateOut,
    DiscoveryImportRequest,
    DiscoveryImportResponse,
    DiscoveryRequest,
    DiscoveryRunOut,
)
from app.services.discovery_service import (
    dismiss_candidate,
    get_latest_discovery_run,
    import_candidates_to_canvas,
    run_discovery,
)


router = APIRouter(tags=["discovery"])


@router.post("/workspaces/{workspace_id}/discover", response_model=DiscoveryRunOut)
async def discover_papers(workspace_id: str, payload: DiscoveryRequest) -> DiscoveryRunOut:
    return await run_discovery(workspace_id, payload)


@router.get("/workspaces/{workspace_id}/discovery/latest", response_model=DiscoveryRunOut | None)
def latest_discovery(workspace_id: str) -> DiscoveryRunOut | None:
    return get_latest_discovery_run(workspace_id)


@router.post("/discovery/{run_id}/import", response_model=DiscoveryImportResponse)
async def import_discovered_papers(
    run_id: str,
    payload: DiscoveryImportRequest,
) -> DiscoveryImportResponse:
    return await import_candidates_to_canvas(run_id, payload)


@router.post("/discovery/candidates/{candidate_id}/dismiss", response_model=DiscoveryCandidateOut)
def dismiss_discovered_candidate(candidate_id: str) -> DiscoveryCandidateOut:
    return dismiss_candidate(candidate_id)
