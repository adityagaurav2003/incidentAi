"""Read-only stdio tools for the shared workspace or optional authenticated mode."""
from typing import Annotated
from uuid import UUID

from fastapi.security import HTTPAuthorizationCredentials
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import current_user, workspace_user
from app.db.session import get_engine
from app.schemas.api import IncidentResponse
from app.services.incidents import get_incident
from app.services.knowledge import retrieve

server = FastMCP('IncidentAI read-only')


class SearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    k: int = Field(default=3, ge=1, le=5)


def authorized_user(db):
    if not get_settings().auth_enabled:
        return workspace_user(db)
    token = get_settings().mcp_access_token.get_secret_value()
    return current_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token), db)


@server.tool()
def search_runbooks(query: Annotated[str, Field(min_length=1, max_length=500)], k: Annotated[int, Field(ge=1, le=5)] = 3) -> list[dict]:
    data = SearchInput(query=query, k=k)
    with Session(get_engine()) as db:
        user = authorized_user(db)
        return retrieve(db, data.query, user.id, data.k, runbooks_only=True)


@server.tool()
def get_incident_details(incident_id: UUID) -> dict:
    incident_id = UUID(str(incident_id))
    with Session(get_engine()) as db:
        user = authorized_user(db)
        return IncidentResponse.model_validate(get_incident(db, user.id, incident_id)).model_dump(mode='json')


if __name__ == '__main__':
    server.run(transport='stdio')
