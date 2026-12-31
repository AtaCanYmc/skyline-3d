"""Tests for the HTTP API."""

from __future__ import annotations

import inspect
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
import anyio
from fastapi.testclient import TestClient

import api_builds
from skyline_3d import api, core, worker
from skyline_3d.core import osm, places
from skyline_3d.worker import Limits

FIXTURE = api_builds.FIXTURE
CENTER = {"lat": 38.4237, "lon": 27.1428, "radius_m": 200}


@contextmanager
def _serve(**options: Any) -> Iterator[TestClient]:
    app = api.create_app(**{"build": api_builds.offline, **options})
    with TestClient(app, base_url="http://localhost") as client:
        yield client


@pytest.fixture
def client() -> Iterator[TestClient]:
    with _serve() as client:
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


def test_dry_run_reports_the_plan_without_files() -> None:
    options = CENTER | {"dry_run": True, "format": "stl", "tiles": "auto", "bed": "100x100x250"}
    with _serve(build=api_builds.without_mesh) as client:
        job = _finish(client, client.post("/models", json=options))
    assert (job["status"], job["files"]) == ("done", []), job["error"]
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


def test_failed_builds_say_why() -> None:
    expected = {
        "busy": "The map server is busy.",
        "bug": "Unexpected error. The log of the server has the details.",
        "crash": "The process ended early",
        "memory": "Not enough memory.",
    }
    # Each build fails alone, and the server goes on.
    with _serve(build=api_builds.by_label) as client:
        for label, text in expected.items():
            options = CENTER | {"label": label, "frame_mm": 5.0}
            job = _finish(client, client.post("/models", json=options))
            assert (job["status"], job["files"]) == ("failed", [])
            assert job["error"].startswith(text)


def test_slow_builds_are_ended() -> None:
    with _serve(build=api_builds.slow, limits=Limits(seconds=1.0)) as client:
        job = _finish(client, client.post("/models", json=CENTER))
        assert job["status"] == "failed"
        assert "Stopped after 1 seconds" in job["error"]


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux limits the memory")
def test_hungry_builds_are_ended() -> None:
    options = CENTER | {"label": "hungry", "frame_mm": 5.0}
    with _serve(build=api_builds.by_label, limits=Limits(memory_mb=2048)) as client:
        job = _finish(client, client.post("/models", json=options))
        assert job["status"] == "failed"
        assert "This server allows 2048 MB" in job["error"]


def test_wrong_limits_are_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        api.main(["--max-minutes", "0"])
    assert "time limit" in capsys.readouterr().err
    monkeypatch.setattr(worker, "MEMORY_LIMIT_SUPPORTED", False)
    with pytest.raises(ValueError, match="needs Linux"):
        Limits(memory_mb=1024)
    monkeypatch.setattr(worker, "MEMORY_LIMIT_SUPPORTED", True)
    with pytest.raises(ValueError, match="1024 MB or more"):
        Limits(memory_mb=10)


def test_large_requests_are_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "MAX_REQUEST_BYTES", 1_000)
    answer = client.post("/models", json=CENTER | {"route": "x" * 2_000})
    assert answer.status_code == 413
    assert "larger than" in answer.json()["detail"]
    # Files to check have their own, higher limit.
    assert (
        client.post("/inspect?format=stl", content=b"x" * 2_000, headers=BINARY).status_code == 422
    )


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


def _started(client: TestClient, answer: Any) -> Any:
    """Wait until the process of a slow build runs, and return the job."""
    assert answer.status_code == 202, answer.text
    number = answer.headers["Location"].rsplit("/", 1)[1]
    job = client.app.state.jobs.get(number)  # type: ignore[attr-defined]
    for _ in range(600):
        if (job.folder / "started").exists():
            return job
        time.sleep(0.05)
    pytest.fail("The build did not start.")


def test_waiting_builds_are_limited_and_can_be_deleted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "MAX_WAITING", 1)
    monkeypatch.setattr(api, "MAX_FINISHED", 1)
    with _serve(build=api_builds.slow) as client:
        first = client.post("/models", json=CENTER)
        running = _started(client, first)
        second = client.post("/models", json=CENTER)
        assert client.get(second.headers["Location"]).json()["status"] == "queued"
        full = client.post("/models", json=CENTER)
        assert full.status_code == 503
        assert full.headers["Retry-After"]
        assert client.delete(second.headers["Location"]).status_code == 204
        third = client.post("/models", json=CENTER)
        (running.folder / "go").touch()
        (_started(client, third).folder / "go").touch()
        assert _finish(client, third)["status"] == "done"
        # Only the latest finished build is kept.
        assert client.get(first.headers["Location"]).status_code == 404


def test_running_build_can_be_stopped() -> None:
    with _serve(build=api_builds.slow) as client:
        answer = client.post("/models", json=CENTER)
        job = _started(client, answer)
        assert client.delete(answer.headers["Location"]).status_code == 204
        assert client.get(answer.headers["Location"]).status_code == 404
        # The only worker is free again once this has run. The build itself would never end.
        client.app.state.jobs._worker.submit(lambda: None).result(30)  # type: ignore[attr-defined]
        assert job.error == "The server was stopped."
        assert not job.folder.exists()
        # Leaving the server stops this one too.
        _started(client, client.post("/models", json=CENTER))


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


def test_map_page_offers_known_options_and_only_loads_map_images(client: TestClient) -> None:
    answer = client.get("/")
    assert answer.headers["content-type"].startswith("text/html")
    policy = answer.headers["Content-Security-Policy"]
    assert policy.startswith("default-src 'none'")
    assert "frame-ancestors 'none'" in policy
    fields = set(re.findall(r'<(?:input|select) name="(\w+)"', answer.text))
    assert {"radius_m", "layers", "format"} <= fields <= set(api.ModelRequest.model_fields)
    # The credit of the map images is required by their terms.
    assert "openstreetmap.org/copyright" in answer.text
    assert client.get("/health").json()["max_radius_m"] == api.MAX_RADIUS_M


def test_preview_is_shown_without_access_to_the_server(client: TestClient) -> None:
    job = _finish(client, client.post("/models", json=CENTER | {"preview": "html"}))
    url = f"/models/{job['id']}/files/preview.html"
    for query, kind in (("", "attachment"), ("?view=true", "inline")):
        answer = client.get(url + query)
        assert answer.headers["Content-Disposition"].startswith(f"{kind};")
        policy = answer.headers["Content-Security-Policy"]
        assert "sandbox allow-scripts;" in policy
        assert "allow-same-origin" not in policy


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


def test_create_app_and_cli_reject_invalid_max_radius() -> None:
    for bad in (0.0, -10.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="maximum radius"):
            api.create_app(max_radius_m=bad)
    with pytest.raises(SystemExit) as exc:
        api.main(["--max-radius", "0", "--openapi"])
    assert exc.value.code == 2


def test_inspect_accepts_case_insensitive_content_type(client: TestClient) -> None:
    import trimesh

    stl_bytes = trimesh.creation.box((10.0, 10.0, 5.0)).export(file_type="stl")
    resp = client.post(
        "/inspect?format=stl",
        content=stl_bytes,
        headers={"Content-Type": "Application/Octet-Stream; charset=binary"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_watertight"] is True


def test_api_helpers_zip_bomb_unexpected_worker_error_and_view_mode(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zipfile

    import trimesh

    # Direct in-process coverage for _measure_file and _build_files helpers.
    box_path = tmp_path / "box.stl"
    trimesh.creation.box((10.0, 10.0, 5.0)).export(str(box_path), file_type="stl")
    measured = api._measure_file(box_path, (200.0, 200.0, 200.0), lambda _: None)
    assert measured["is_watertight"] is True
    assert measured["print"]["fits_bed"] is True

    # Zip-bomb guard rejects archives whose unpacked size exceeds MAX_UNPACKED_BYTES.
    bomb = tmp_path / "bomb.3mf"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("3D/3dmodel.model", b"0" * 4096)
    monkeypatch.setattr(api, "MAX_UNPACKED_BYTES", 1024)
    with pytest.raises(ValueError, match="too large when it is unpacked"):
        api._inspect(bomb, None, api.Limits(10.0, None))

    # Unexpected exception inside worker.run is caught and masked in job.error.
    def boom(*args: object, **kwargs: object) -> Any:
        raise RuntimeError("internal secret crash")

    monkeypatch.setattr(api.worker, "run", boom)
    failed = _finish(client, client.post("/models", json=CENTER | {"format": "stl"}))
    assert failed["status"] == "failed"
    assert "secret" not in failed["error"]

    # Invalid --max-minutes rejected cleanly by CLI parser.
    with pytest.raises(SystemExit) as exc:
        api.main(["--max-minutes", "0", "--openapi"])
    assert exc.value.code == 2


def test_uploads_are_refused_while_too_many_are_open(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = threading.Event(), threading.Event()
    save = api._save_upload

    async def slow_save(request: Any, path: Path) -> None:
        started.set()
        while not release.is_set():
            await anyio.sleep(0.01)
        await save(request, path)

    monkeypatch.setattr(api, "MAX_UPLOADS", 1)
    monkeypatch.setattr(api, "_save_upload", slow_save)

    def post() -> Any:
        return client.post("/inspect?format=stl", content=b"", headers=BINARY)

    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(post)
        try:
            assert started.wait(10)
            refused = post()
        finally:
            release.set()
        assert (refused.status_code, refused.headers["retry-after"]) == (503, "10")
        # The file is empty, and a failed check must free its place too.
        assert first.result(30).status_code == 422
    assert post().status_code == 422
