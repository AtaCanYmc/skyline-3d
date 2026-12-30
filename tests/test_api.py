"""Tests for the HTTP API."""

from __future__ import annotations

import inspect
import io
import json
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from skyline_3d import api, core
from skyline_3d.core import osm, pipeline, places

FIXTURE = Path(__file__).parent / "fixtures" / "sample_overpass.json"
CENTER = {"lat": 38.4237, "lon": 27.1428, "radius_m": 200}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(osm, "fetch_overpass_payload", lambda *args, **kwargs: payload)
    with TestClient(api.create_app(), base_url="http://localhost") as client:
        yield client


def _finish(client: TestClient, answer: Any) -> dict[str, Any]:
    assert answer.status_code == 202, answer.text
    for _ in range(600):
        job = client.get(answer.headers["Location"]).json()
        if job["status"] in ("done", "failed"):
            return dict(job)
        time.sleep(0.05)
    pytest.fail("The build did not finish.")


def test_every_build_option_is_offered_with_its_default() -> None:
    options = inspect.signature(core.build_model).parameters
    fields = api.ModelRequest.model_fields
    # Paths on the server, and switches that make no sense for a client.
    server = {"out", "groups", "data", "input_osm", "cache_dir", "allow_non_manifold"}
    server |= {"progress"}
    assert set(fields) - {"format", "area_name"} == set(options) - server
    for name in set(fields) & set(options) - {"lat", "lon", "highlight"}:
        assert fields[name].default == options[name].default, name


def test_build_download_and_delete(client: TestClient, tmp_path: Path) -> None:
    options = CENTER | {"layers": True, "preview": "html", "highlight": []}
    job = _finish(client, client.post("/models", json=options))
    assert job["error"] is None
    assert job["result"]["is_watertight"] is True
    assert job["result"]["building_count"] == 4
    assert job["result"]["map_credit"] == "© OpenStreetMap contributors"
    assert "path" not in job["result"]
    assert [file["name"] for file in job["files"]] == ["city.3mf", "preview.html"]

    model = client.get(job["files"][0]["url"])
    assert "attachment" in model.headers["content-disposition"]
    assert len(model.content) == job["files"][0]["size_bytes"]
    saved = tmp_path / "city.3mf"
    saved.write_bytes(model.content)
    assert core.inspect_mesh(saved).is_watertight

    url = f"/models/{job['id']}"
    assert client.get(f"{url}/files/..%2Froute.gpx").status_code == 404
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.get(job["files"][0]["url"]).status_code == 404


def test_files_can_disappear_while_they_are_requested(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = _finish(client, client.post("/models", json=CENTER | {"format": "stl"}))
    url, size = job["files"][0]["url"], job["files"][0]["size_bytes"]
    folder = client.app.state.jobs.get(job["id"]).folder  # type: ignore[attr-defined]
    read = api._chunks

    def delete_first(file: Any) -> Iterator[bytes]:
        shutil.rmtree(folder, ignore_errors=True)
        yield from read(file)

    # A download that has started gets the whole file.
    monkeypatch.setattr(api, "_chunks", delete_first)
    assert len(client.get(url).content) == size
    # Later requests, which may have found the job just before it was deleted, do not crash.
    shutil.rmtree(folder, ignore_errors=True)
    assert client.get(f"/models/{job['id']}").json()["files"] == job["files"]
    assert client.get(url).status_code == 404


def test_dry_run_reports_the_plan_without_files(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_mesh(*args: object, **kwargs: object) -> Any:
        pytest.fail("A mesh was built.")

    monkeypatch.setattr(pipeline, "build_blocks_mesh", no_mesh)
    options = CENTER | {"dry_run": True, "format": "stl", "tiles": "auto", "bed": "100x100x250"}
    job = _finish(client, client.post("/models", json=options))
    assert (job["status"], job["files"]) == ("done", [])
    result = job["result"]
    assert result["building_count"] == 4
    assert (result["scale"], result["size_mm"]) == (2500.0, [160.0, 160.0])
    assert result["tile_grid"] == [2, 2]
    assert "is_watertight" not in result


BINARY = {"Content-Type": "application/octet-stream"}


@pytest.mark.parametrize("suffix", ["stl", "3mf"])
def test_inspect_reports_an_uploaded_file(client: TestClient, tmp_path: Path, suffix: str) -> None:
    out = tmp_path / f"city.{suffix}"
    built = core.build_model(
        38.4237, 27.1428, out, radius_m=200, input_osm=FIXTURE, layers=suffix == "3mf"
    )
    url = f"/inspect?format={suffix}&bed=150x150x250"
    answer = client.post(url, content=out.read_bytes(), headers=BINARY)
    assert answer.status_code == 200, answer.text
    report = answer.json()
    assert report["is_watertight"] is True
    assert report["volume_mm3"] == pytest.approx(built.report.volume_mm3, rel=1e-3)
    assert report["print"]["fits_bed"] is False
    assert "path" not in report


def test_inspect_refuses_what_it_cannot_measure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def post(content: bytes, query: str = "format=stl", **headers: str) -> Any:
        return client.post(f"/inspect?{query}", content=content, headers=BINARY | headers)

    for content, query in ((b"", "format=stl"), (b"no mesh", "format=3mf"), (b"x", "format=obj")):
        answer = post(content, query)
        assert answer.status_code == 422, answer.text
        assert "skyline-3d-api-" not in answer.text
    assert "bed" in post(b"x", "format=stl&bed=big").json()["detail"].lower()
    assert post(b"x", **{"Content-Type": "text/plain"}).status_code == 415
    damaged = io.BytesIO()
    with zipfile.ZipFile(damaged, "w") as archive:
        archive.writestr("a", "1")
        archive.writestr("b", "2")
    content = damaged.getvalue()
    last = content.rindex(b"PK\x01\x02")
    answer = post(content[:last] + b"XXXX" + content[last + 4 :], "format=3mf")
    assert answer.status_code == 422
    assert "Could not read" in answer.json()["detail"]

    monkeypatch.setattr(api, "MAX_UPLOAD_BYTES", 10)
    assert post(b"x" * 11).status_code == 413

    monkeypatch.setattr(api, "MAX_UPLOAD_BYTES", 10_000)
    monkeypatch.setattr(api, "MAX_UNPACKED_BYTES", 1_000)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("3D/3dmodel.model", b" " * 2_000)
    assert "too large" in post(packed.getvalue(), "format=3mf").json()["detail"]


def test_route_and_tiles(client: TestClient) -> None:
    points = "".join(
        f'<trkpt lat="{38.4227 + i * 0.0004}" lon="{27.1418 + i * 0.0004}"/>' for i in range(5)
    )
    route = f"<gpx><trk><trkseg>{points}</trkseg></trk></gpx>"
    options = CENTER | {"format": "stl", "route": route, "tiles": "2x1"}
    job = _finish(client, client.post("/models", json=options))
    names = ["city-r1c1.stl", "city-r1c2.stl"]
    assert [file["name"] for file in job["files"]] == names, job["error"]
    assert [tile["file"] for tile in job["result"]["tiles"]] == names


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"lat": 100.0},
        {"label": "Konak"},
        {"width_mm": -1},
        {"format": "stl", "palette": "night"},
        {"tiles": "auto"},
        {"route": "no xml"},
        {"area": {"type": "Point"}, "lat": None, "lon": None, "radius_m": None},
        {"area": {}, "area_name": "Konak"},
        {"mode": "cube"},
        {"out": "/tmp/city.stl"},
    ],
)
def test_wrong_options_are_refused_before_the_download(
    options: dict[str, Any], client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_network(*args: object, **kwargs: object) -> Any:
        pytest.fail("The network was used.")

    monkeypatch.setattr(osm, "fetch_overpass_payload", no_network)
    monkeypatch.setattr(places, "_request", no_network)
    answer = client.post("/models", json=CENTER | options if options else {})
    assert answer.status_code == 422, answer.text
    assert answer.json()["detail"]
    assert not list(client.app.state.jobs._root.iterdir())  # type: ignore[attr-defined]


def test_errors_do_not_show_the_folder_of_the_server(client: TestClient) -> None:
    detail = client.post("/models", json=CENTER | {"route": "no xml"}).json()["detail"]
    assert "route.gpx" in detail
    assert "skyline-3d-api-" not in detail


def test_failed_builds_say_why(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(error: Exception) -> None:
        def fetch(*args: object, **kwargs: object) -> Any:
            raise error

        monkeypatch.setattr(osm, "fetch_overpass_payload", fetch)

    fail(osm.OverpassError("The map server is busy."))
    assert (
        _finish(client, client.post("/models", json=CENTER))["error"] == "The map server is busy."
    )
    fail(KeyError("secret detail"))
    job = _finish(client, client.post("/models", json=CENTER))
    assert job["status"] == "failed"
    assert "secret" not in job["error"]
    assert job["files"] == []


def test_place_errors_have_their_own_status(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(places, "DEFAULT_CACHE_DIR", tmp_path)
    monkeypatch.setattr(places, "_request", lambda *args: b"[]")
    assert client.get("/places", params={"name": "Nowhere"}).status_code == 404
    assert client.post("/models", json={"area_name": "Nowhere"}).status_code == 404
    assert client.get("/places", params={"name": " "}).status_code == 422

    def offline(*args: object) -> bytes:
        raise places.PlaceError("Place lookup failed: offline")

    monkeypatch.setattr(places, "_request", offline)
    assert client.get("/places", params={"name": "Konak"}).status_code == 502


def test_waiting_builds_are_limited_and_can_be_deleted(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = threading.Event(), threading.Event()
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def slow(*args: object, **kwargs: object) -> Any:
        started.set()
        release.wait(30)
        return payload

    monkeypatch.setattr(osm, "fetch_overpass_payload", slow)
    monkeypatch.setattr(api, "MAX_WAITING", 1)
    monkeypatch.setattr(api, "MAX_FINISHED", 1)
    try:
        first = client.post("/models", json=CENTER)
        assert started.wait(30)
        second = client.post("/models", json=CENTER)
        assert client.get(second.headers["Location"]).json()["status"] == "queued"
        full = client.post("/models", json=CENTER)
        assert full.status_code == 503
        assert full.headers["Retry-After"]
        assert client.delete(second.headers["Location"]).status_code == 204
        third = client.post("/models", json=CENTER)
    finally:
        release.set()
    assert _finish(client, third)["status"] == "done"
    # Only the latest finished build is kept.
    assert client.get(first.headers["Location"]).status_code == 404


def test_running_build_can_be_stopped(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    started, release = threading.Event(), threading.Event()
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def slow(*args: object, **kwargs: object) -> Any:
        started.set()
        release.wait(30)
        return payload

    def no_mesh(*args: object, **kwargs: object) -> Any:
        pytest.fail("The build went on.")

    monkeypatch.setattr(osm, "fetch_overpass_payload", slow)
    try:
        url = client.post("/models", json=CENTER).headers["Location"]
        assert started.wait(30)
        jobs = client.app.state.jobs  # type: ignore[attr-defined]
        job = jobs.get(url.rsplit("/", 1)[1])
        with monkeypatch.context() as patch:
            patch.setattr(pipeline, "build_blocks_layers", no_mesh)
            patch.setattr(pipeline, "build_blocks_mesh", no_mesh)
            assert client.delete(url).status_code == 204
            assert client.get(url).status_code == 404
            release.set()
            # The only worker is free again once this has run.
            jobs._worker.submit(lambda: None).result(30)
    finally:
        release.set()
    assert job.error == "The server was stopped."
    assert not job.folder.exists()
    assert _finish(client, client.post("/models", json=CENTER))["status"] == "done"


def test_large_areas_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*args: object, **kwargs: object) -> Any:
        pytest.fail("The network was used.")

    monkeypatch.setattr(osm, "fetch_overpass_payload", no_network)
    ring = [[27.10, 38.40], [27.20, 38.40], [27.20, 38.45], [27.10, 38.45], [27.10, 38.40]]
    area = {"type": "Polygon", "coordinates": [ring]}
    with TestClient(api.create_app(max_radius_m=400), base_url="http://localhost") as client:
        for options in ({"lat": 38.4, "lon": 27.1}, CENTER | {"radius_m": 401}, {"area": area}):
            answer = client.post("/models", json=options)
            assert answer.status_code == 422
            assert "400 m is allowed" in answer.json()["detail"]


def test_other_websites_cannot_use_a_local_server(client: TestClient) -> None:
    assert client.get("/health", headers={"Host": "evil.example"}).status_code == 400
    # A page of another site may send this content type without asking the server first.
    plain = client.post(
        "/models", content=json.dumps(CENTER), headers={"Content-Type": "text/plain"}
    )
    assert plain.status_code == 422


def test_files_are_deleted_when_the_server_stops() -> None:
    with TestClient(api.create_app(), base_url="http://localhost") as client:
        root = client.app.state.jobs._root  # type: ignore[attr-defined]
        assert root.is_dir()
    assert not root.exists()


def test_command_prints_the_openapi_description(capsys: pytest.CaptureFixture[str]) -> None:
    api.main(["--openapi"])
    paths = json.loads(capsys.readouterr().out)["paths"]
    assert set(paths) == {
        "/health",
        "/inspect",
        "/places",
        "/models",
        "/models/{model_id}",
        "/models/{model_id}/files/{name}",
    }


def test_core_and_cli_do_not_need_fastapi() -> None:
    code = (
        "import sys; sys.modules['fastapi'] = None\n"
        "import skyline_3d.cli\n"
        "try:\n    import skyline_3d.api\n"
        "except SystemExit as exc:\n    print(exc)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert "skyline-3d[api]" in done.stdout


@pytest.mark.parametrize(
    "options",
    [
        {"area_name": "Konak", "lat": 38.4, "lon": 27.1},
        {"area_name": "Konak", "radius_m": 300},
        {"area_name": "Konak", "shape": "circle"},
        {"area_name": "Konak", "mode": "horizon"},
        {"area_name": "Konak", "frame_mm": 5.0, "label": "Konak"},
    ],
)
def test_area_name_conflicts_refused_before_geocoder_network_call(
    options: dict[str, Any], client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_network(*args: object, **kwargs: object) -> Any:
        pytest.fail("Nominatim should not be called for conflicting options.")

    monkeypatch.setattr(places, "_request", no_network)
    answer = client.post("/models", json=options)
    assert answer.status_code == 422, answer.text


def test_closing_server_rejects_new_jobs_and_zero_retention_expires(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "MAX_FINISHED", 0)
    accepted = client.post("/models", json=CENTER | {"format": "stl"})
    assert accepted.status_code == 202
    # With MAX_FINISHED == 0, completed jobs are expired immediately (no [:-0] slice bug).
    for _ in range(600):
        resp = client.get(accepted.headers["Location"])
        if resp.status_code == 404:
            break
        time.sleep(0.05)
    else:
        pytest.fail("Finished job did not expire when MAX_FINISHED == 0.")

    assert client.delete("/models/nonexistent").status_code == 404

    client.app.state.jobs._closing = True  # type: ignore[attr-defined]
    closing = client.post("/models", json=CENTER)
    assert closing.status_code == 503
