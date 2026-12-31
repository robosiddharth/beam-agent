"""Unit tests for the BTIE TV REST API router (``beam_cli.web_routers.tv``)."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from beam_cli.web_routers.tv import router as tv_router
from tools.tv.types import TVBrand, TVDevice, TVExecutionResult, TVPowerState


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(tv_router)
    return TestClient(app)


def test_tv_status_endpoint(client):
    response = client.get("/api/tv/status")
    assert response.status_code == 200
    data = response.json()
    assert data["engine"] == "BTIE"
    assert "zero_dpad" in data
    assert data["zero_dpad"] is True
    assert "paired_devices_count" in data


def test_tv_catalog_endpoint(client):
    response = client.get("/api/tv/catalog")
    assert response.status_code == 200
    data = response.json()
    assert "catalog" in data
    catalog = data["catalog"]
    assert len(catalog) >= 5
    brand_names = [item["brand_name"] for item in catalog]
    assert "Samsung" in brand_names
    assert "LG" in brand_names
    assert "Sony" in brand_names
    assert "Roku" in brand_names
    assert "Vizio" in brand_names


def test_tv_devices_list_empty_or_valid(client):
    response = client.get("/api/tv/devices")
    assert response.status_code == 200
    data = response.json()
    assert "devices" in data
    assert isinstance(data["devices"], list)


def test_tv_action_validation_errors(client):
    # Missing title_or_link for play
    resp = client.post("/api/tv/action", json={"action": "play"})
    assert resp.status_code == 400

    # Missing query for search
    resp = client.post("/api/tv/action", json={"action": "search"})
    assert resp.status_code == 400

    # Unknown action
    resp = client.post("/api/tv/action", json={"action": "unknown_action_xyz"})
    assert resp.status_code == 400


def test_registering_tv_routes_does_not_load_device_drivers():
    """A desktop launch should not initialize TV integrations before a TV request."""
    import subprocess
    import sys

    subprocess.run([sys.executable, "-c", """
import sys
from fastapi import FastAPI
from beam_cli.web_routers.tv import router, get_tv_catalog

app = FastAPI()
app.include_router(router)
assert "/api/tv/catalog" in app.openapi()["paths"]
assert "tools.tv.adapters" not in sys.modules
assert any(item["brand_name"] == "Roku" for item in get_tv_catalog()["catalog"])
"""], check=True, timeout=30)
