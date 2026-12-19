"""Live vault revision cursor used by app/extension realtime sync."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from tests.conftest import register_and_login


def _auth(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.mark.asyncio
async def test_sync_revision_requires_auth(client: AsyncClient) -> None:
    response = await client.get("/sync/revision")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_sync_revision_tracks_pushes(
    client: AsyncClient,
    register_payload: dict,
) -> None:
    tokens = await register_and_login(client, register_payload)
    headers = _auth(tokens)

    empty = await client.get("/sync/revision", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["server_revision"] == 0

    entry_uuid = str(uuid.uuid4())
    push = await client.post(
        "/sync",
        headers=headers,
        json={
            "since_revision": 0,
            "collections": [],
            "entries": [
                {
                    "uuid": entry_uuid,
                    "collection_uuid": None,
                    "encrypted_payload": "cipher",
                    "revision": 1,
                    "is_deleted": False,
                }
            ],
        },
    )
    assert push.status_code == 200
    pushed_revision = push.json()["server_revision"]
    assert pushed_revision > 0

    current = await client.get("/sync/revision", headers=headers)
    assert current.status_code == 200
    assert current.json()["server_revision"] == pushed_revision

    pull = await client.post(
        "/sync",
        headers=headers,
        json={"since_revision": pushed_revision, "collections": [], "entries": []},
    )
    assert pull.status_code == 200
    assert pull.json()["entries"] == []
    assert pull.json()["server_revision"] == pushed_revision
