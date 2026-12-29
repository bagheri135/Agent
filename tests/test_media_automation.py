"""Tests for Phase 04 Desktop & Media Automation (Pillow batch & Photoshop .jsx)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.api.auth import SCOPE_ADMIN, ApiToken, TokenRegistry, hash_token
from agent.audit import AuditLog, AuditOutcome
from agent.db.models import Base
from agent.db.session import Database
from agent.main import create_app
from agent.media_automation import (
    PhotoshopScriptSpec,
    build_safe_output_path,
    check_media_capabilities,
    generate_photoshop_jsx,
)


class FakePhotoshopExecutor:
    """Mock Photoshop COM runner capturing generated script paths."""

    def __init__(self) -> None:
        self.scripts: list[Path] = []

    def run_script(self, script_path: Path) -> dict[str, Any]:
        self.scripts.append(script_path)
        return {"executed": True, "backend": "mock-com"}


def _build_client(tmp_path: Path) -> tuple[TestClient, AuditLog]:
    db_path = tmp_path / "media.db"
    database = Database(f"sqlite:///{db_path}")
    Base.metadata.create_all(database.engine)
    audit_log = AuditLog()
    registry = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token("admin-token"),
                scopes=frozenset({SCOPE_ADMIN}),
            )
        ]
    )
    app = create_app(database=database, token_registry=registry, audit_log=audit_log)
    return TestClient(app), audit_log


def test_build_safe_output_path_never_overwrites(tmp_path: Path) -> None:
    src = tmp_path / "photo.png"
    src.write_bytes(b"original")

    p1, rel1 = build_safe_output_path(tmp_path, "photo.png", output_dir_rel="output")
    assert p1.resolve() != src.resolve()
    assert rel1 == "output/photo_edited.png"
    p1.write_bytes(b"first")

    p2, rel2 = build_safe_output_path(tmp_path, "photo.png", output_dir_rel="output")
    assert p2.resolve() != p1.resolve()
    assert rel2 == "output/photo_edited_1.png"


def test_generate_photoshop_jsx_and_mock_execute(tmp_path: Path) -> None:
    src = tmp_path / "poster.psd"
    src.write_bytes(b"fake-psd")
    fake_ps = FakePhotoshopExecutor()

    result = generate_photoshop_jsx(
        tmp_path,
        PhotoshopScriptSpec(
            source_path="poster.psd",
            output_dir="exports",
            output_format="JPEG",
            action_name="Sharpen Pro",
            action_set="Studio Pack",
            text_layer_name="Headline",
            text_layer_value='Sale "50%" Off',
            brightness=10,
            contrast=5,
        ),
        execute=True,
        executor=fake_ps,
    )

    assert result["executed"] is True
    assert len(fake_ps.scripts) == 1
    assert result["script_path"].endswith(".jsx")
    assert result["output_path"] == "exports/poster_ps.jpg"
    jsx = result["jsx"]
    assert "#target photoshop" in jsx
    assert 'app.doAction("Sharpen Pro", "Studio Pack");' in jsx
    assert r'targetLayer.textItem.contents = "Sale \"50%\" Off";' in jsx
    assert "doc.activeLayer.adjustBrightnessContrast(10, 5);" in jsx
    assert "SaveOptions.DONOTSAVECHANGES" in jsx
    assert src.read_bytes() == b"fake-psd"


def test_media_api_photoshop_and_path_traversal_blocked(tmp_path: Path) -> None:
    client, audit_log = _build_client(tmp_path)
    headers = {"Authorization": "Bearer admin-token"}
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "banner.png").write_bytes(b"png-bytes")

    ws_resp = client.post(
        "/api/v1/workspaces",
        json={"name": "media-ws", "root_path": str(proj)},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["workspace_id"]

    status_resp = client.get("/api/v1/media/status", headers=headers)
    assert status_resp.status_code == 200
    assert "pillow" in status_resp.json()["capabilities"]

    ok = client.post(
        "/api/v1/media/photoshop/jsx",
        json={
            "workspace_id": ws_id,
            "source_path": "banner.png",
            "output_format": "PNG",
            "action_name": "AutoTone",
            "action_set": "Defaults",
        },
        headers=headers,
    )
    assert ok.status_code == 200
    assert ok.json()["script_path"].endswith(".jsx")

    denied = client.post(
        "/api/v1/media/photoshop/jsx",
        json={"workspace_id": ws_id, "source_path": "../secret.psd"},
        headers=headers,
    )
    assert denied.status_code == 403
    assert any(ev.outcome == AuditOutcome.DENIED for ev in audit_log.events())


def test_pillow_batch_if_available(tmp_path: Path) -> None:
    if not check_media_capabilities()["pillow"]:
        pytest.skip("Pillow is not installed in this environment")
    from PIL import Image

    client, _ = _build_client(tmp_path)
    headers = {"Authorization": "Bearer admin-token"}
    proj = tmp_path / "img_proj"
    proj.mkdir()
    orig = proj / "sample.png"
    Image.new("RGB", (200, 100), color=(40, 80, 120)).save(orig, format="PNG")

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "img-ws", "root_path": str(proj)},
        headers=headers,
    ).json()["workspace_id"]

    resp = client.post(
        "/api/v1/media/pillow/batch",
        json={
            "workspace_id": ws_id,
            "input_paths": ["sample.png"],
            "width": 100,
            "height": 50,
            "brightness": 1.2,
            "watermark_text": "Agent",
            "output_format": "WEBP",
        },
        headers=headers,
    )
    assert resp.status_code == 200
    item = resp.json()["items"][0]
    assert item["width"] == 100
    assert item["height"] == 50
    assert item["format"] == "WEBP"
    out_file = proj / item["output"]
    assert out_file.exists()
    with Image.open(orig) as im:
        assert im.size == (200, 100)
