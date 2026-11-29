import asyncio
import os
import sys
from contextlib import nullcontext
from uuid import UUID

import pytest
from fastapi import HTTPException
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select

from app import mcp_server
from app.core.config import get_settings
from app.models import Investigation, KnowledgeDocument, ReviewDecision
from app.services import knowledge
from app.services.knowledge import retrieve


def new_report(client, headers):
    incident = client.post('/api/v1/incidents', headers=headers, json={'title': 'Database timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}).json()
    started = client.post(f"/api/v1/incidents/{incident['id']}/investigations", headers=headers, json={})
    assert started.status_code == 202
    return incident, started.json()


def test_approve_indexes_private_history(client, db, account, worker):
    user, headers = account()
    _, report = new_report(client, headers)
    response = client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'approve', 'notes': 'Checked metrics'})
    assert response.status_code == 200 and response.json()['status'] == 'approved'
    assert retrieve(db, 'database timeout', UUID(user['id']))
    assert db.scalar(select(func.count()).select_from(ReviewDecision)) == 1
    assert client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'reject'}).status_code == 409


def test_reject_and_unauthorized_review(client, db, account, worker):
    _, headers = account()
    _, report = new_report(client, headers)
    _, other = account('other@example.com')
    assert client.post(f"/api/v1/investigations/{report['id']}/review", headers=other, json={'decision': 'approve'}).status_code == 404
    assert client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'reject'}).json()['status'] == 'rejected'
    assert db.scalar(select(func.count()).select_from(KnowledgeDocument)) == 0


def test_revision_limits_and_context(client, db, account, worker, monkeypatch):
    from app.ai import workflow
    from app.ai.reporting import sample_report
    captured = []
    def generate(state):
        captured.append(state)
        return sample_report()
    monkeypatch.setattr(workflow, 'generate', generate)
    _, headers = account()
    _, report = new_report(client, headers)
    url = f"/api/v1/investigations/{report['id']}/review"
    assert client.post(url, headers=headers, json={'decision': 'request_revision'}).status_code == 422
    for revision in [1, 2]:
        response = client.post(url, headers=headers, json={'decision': 'request_revision', 'notes': f'Check metrics {revision}'})
        assert response.status_code == 200
        current = client.get('/api/v1/investigations/' + report['id'], headers=headers).json()
        assert current['revision_count'] == revision and current['status'] == 'awaiting_review'
    assert captured[-1]['previous_report']
    assert captured[-1]['feedback'] == 'Check metrics 2'
    assert captured[-1]['logs'] == 'ERROR connection timed out'
    assert client.post(url, headers=headers, json={'decision': 'request_revision', 'notes': 'Third'}).status_code == 409


def test_approval_index_failure_is_atomic(client, db, account, worker, monkeypatch):
    from app.services import reviews
    _, headers = account()
    _, report = new_report(client, headers)
    monkeypatch.setattr(reviews, 'ingest', lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('provider secret')))
    response = client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'approve'})
    assert response.status_code == 503
    db.expire_all()
    assert db.get(Investigation, UUID(report['id'])).status == 'awaiting_review'
    assert db.scalar(select(func.count()).select_from(ReviewDecision)) == 0


def test_mcp_authorization_and_validation(client, db, account, monkeypatch):
    _, headers = account()
    incident = client.post('/api/v1/incidents', headers=headers, json={'title': 'Private', 'service': 'api', 'logs': 'secret ERROR'}).json()
    monkeypatch.setattr(mcp_server, 'Session', lambda *a, **kw: nullcontext(db))
    monkeypatch.setattr(get_settings(), 'mcp_access_token', SecretStr(headers['Authorization'].split()[1]))
    assert mcp_server.get_incident_details(UUID(incident['id']))['logs'] == 'secret ERROR'
    with pytest.raises(ValidationError):
        mcp_server.search_runbooks('query', 0)
    _, other = account('other@example.com')
    monkeypatch.setattr(get_settings(), 'mcp_access_token', SecretStr(other['Authorization'].split()[1]))
    with pytest.raises(HTTPException) as error:
        mcp_server.get_incident_details(UUID(incident['id']))
    assert error.value.status_code == 404
    monkeypatch.setattr(get_settings(), 'mcp_access_token', SecretStr('invalid'))
    with pytest.raises(HTTPException) as error:
        mcp_server.search_runbooks('query')
    assert error.value.status_code == 401


def test_official_mcp_stdio_protocol():
    async def run():
        params = StdioServerParameters(command=sys.executable, args=['-m', 'app.mcp_server'], env={**os.environ, 'MCP_ACCESS_TOKEN': ''})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert {tool.name for tool in tools.tools} == {'search_runbooks', 'get_incident_details'}
                invalid = await session.call_tool('search_runbooks', {'query': 'deadlock', 'k': 0})
                assert invalid.isError
                unauthorized = await session.call_tool('search_runbooks', {'query': 'deadlock', 'k': 3})
                assert unauthorized.isError
    asyncio.run(run())


def test_frontend_serves(client):
    assert client.get('/').status_code == 200
    assert 'Incident desk' in client.get('/').text
    assert client.get('/static/app.js').status_code == 200
    assert client.get('/api/v1/config').json()['demo_mode'] is True
