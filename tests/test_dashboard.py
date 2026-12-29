"""Tests for the Phase 12 Management Dashboard UI endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent.main import create_app


def test_dashboard_serves_html_with_all_views_and_accessibility() -> None:
    app = create_app()
    with TestClient(app) as client:
        res = client.get("/dashboard")
        assert res.status_code == 200
        assert "text/html" in res.headers["content-type"]
        html = res.text

        # All 6 core views
        for view_id in (
            "view-overview",
            "view-agents",
            "view-tasks",
            "view-logs",
            "view-models",
            "view-plugins",
        ):
            assert f'id="{view_id}"' in html

        # Accessibility, i18n RTL/LTR, and theme controls
        assert 'class="skip-link"' in html
        assert 'role="main"' in html
        assert 'dir="rtl"' in html
        assert 'id="langBtn"' in html
        assert 'id="themeBtn"' in html

        # Trailing slash works identically
        res_slash = client.get("/dashboard/")
        assert res_slash.status_code == 200
        assert "Agent Control" in res_slash.text
