"""HTTP API that builds models as background jobs, for scripts and web applications."""

from __future__ import annotations

import argparse
import json
import logging
import math
import mimetypes
import os
import shutil
import tempfile
import threading
import uuid
import zipfile
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Literal

try:
    import uvicorn
    from anyio import CapacityLimiter, to_thread
    from fastapi import FastAPI, HTTPException, Request, Response
    from fastapi.responses import HTMLResponse, StreamingResponse
    from pydantic import BaseModel, ConfigDict, Field
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    from starlette.types import ASGIApp, Message, Receive, Scope, Send
except ImportError as exc:
    raise SystemExit("API support is not installed. Run: pip install 'skyline-3d[api]'") from exc

from skyline_3d import __version__, core, worker
from skyline_3d.core.area import read_area
from skyline_3d.core.normalize import DEFAULT_HEIGHT_M, DEFAULT_ROUTE_MM
from skyline_3d.core.pipeline import DEFAULT_RADIUS_M, OSM_CREDIT
from skyline_3d.core.places import PlaceNotFoundError
from skyline_3d.core.print_report import parse_bed
from skyline_3d.worker import MEMORY_LIMIT_SUPPORTED, Limits, StoppedError, TaskError

logger = logging.getLogger(__name__)

LOCAL_HOSTS = ("localhost", "127.0.0.1")
# A build can need more than a gigabyte of memory, so only one runs at a time.
MAX_WAITING = 10
# One request for a whole region would block the queue for hours.
MAX_RADIUS_M = 5000.0
MAX_FINISHED = 20
MAX_MINUTES = 30.0
MAX_MEMORY_MB = 4096 if MEMORY_LIMIT_SUPPORTED else None
# Options with a long GPX track or a detailed outline. Files to check have a limit of their own.
MAX_REQUEST_BYTES = 10_000_000
CHUNK_BYTES = 256 * 1024
PAGE = Path(__file__).with_name("api.html")
# Map images are the only thing that the page loads from another server.
PAGE_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src https://tile.openstreetmap.org; connect-src 'self'; frame-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
# A preview runs apart from the page, without access to the server.
VIEW_POLICY = "sandbox allow-scripts; frame-ancestors 'self'"
MAX_UPLOAD_BYTES = 100_000_000
# Files that are received, waiting or measured at the same time. They fill the disk until then.
MAX_UPLOADS = 3
# A small archive can unpack to any size.
MAX_UNPACKED_BYTES = 1_000_000_000
UPLOAD_TYPE = "application/octet-stream"
UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {UPLOAD_TYPE: {"schema": {"type": "string", "format": "binary"}}},
    }
}

Status = Literal["queued", "running", "done", "failed"]


class ModelRequest(BaseModel):
    """Options of a model. The names and defaults are those of ``core.build_model``."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    format: Literal["stl", "3mf"] = Field("3mf", description="File type of the model.")
    preview: Literal["html", "png", "svg"] | None = Field(
        None, description="Also write an offline 3D page, a picture or a plan."
    )
    lat: float | None = Field(None, description="Latitude of the center, WGS84.")
    lon: float | None = Field(None, description="Longitude of the center, WGS84.")
    radius_m: float | None = Field(
        None, description="Half the side length of the area in meters, 500 if not set."
    )
    area: dict[str, Any] | None = Field(
        None, description="GeoJSON polygon in WGS84 that becomes the outline of the base."
    )
    area_name: str | None = Field(
        None, description="Name of a district or island. Its border becomes the outline."
    )
    width_mm: float = Field(160.0, description="Width of the base without the frame.")
    base_mm: float = Field(2.5, description="Thickness of the base.")
    min_wall_mm: float = Field(0.8, description="Thinner building sections are left out.")
    z_scale: float = Field(1.0, description="Vertical scale of the buildings.")
    default_height_m: float = Field(
        DEFAULT_HEIGHT_M, description="Height of buildings without a height tag."
    )
    estimate_heights: bool = Field(
        False, description="Use the median of the known heights in the area as the default."
    )
    vary_default_height: bool = Field(False, description="Vary the default height by up to 20%.")
    min_tower_mm: float = Field(0.0, description="Widen thin towers to this width.")
    layers: bool = Field(False, description="Add sea, water, parks, and roads with rails.")
    palette: str | None = Field(
        None, description="Colors of a layered 3MF: classic, night, terracotta or water=#0F5C78."
    )
    shape: Literal["square", "circle", "octagon"] = Field("square", description="Outline.")
    frame_mm: float = Field(0.0, description="Width of the frame.")
    label: str | None = Field(None, description="Raised text on the frame.")
    sublabel: str | None = Field(None, description="Second line of text, needs a 9 mm frame.")
    north_arrow: bool = Field(False, description="North arrow on the frame.")
    scale_bar: bool = Field(False, description="Scale bar on the frame.")
    terrain: bool = Field(False, description="Shape the ground from elevation data.")
    terrain_scale: float = Field(1.0, description="Vertical scale of the ground.")
    terrain_style: Literal["smooth", "steps"] = Field("smooth", description="Slopes or steps.")
    terrain_step_mm: float = Field(1.0, description="Height of one step.")
    wall_mount: bool = Field(False, description="Keyhole on the back, needs a 5 mm base.")
    engrave_credit: bool = Field(False, description="Engrave the map credit into the underside.")
    rotate_deg: float = Field(0.0, description="Turn the city clockwise on the base.")
    highlight: list[str] = Field([], description='OSM ids such as "way/123" to set apart.')
    route: str | None = Field(None, description="Content of a GPX file, raised on the ground.")
    route_mm: float = Field(DEFAULT_ROUTE_MM, description="Width of the route.")
    mode: Literal["blocks", "horizon"] = Field("blocks", description="City plate or skyline.")
    bearing_deg: float = Field(0.0, description="Viewing direction of the skyline.")
    depth_mm: float = Field(6.0, description="Thickness of the skyline.")
    tiles: str | None = Field(None, description='Columns x rows such as "3x2", or "auto".')
    tile_holes: str | None = Field(None, description='Holes between tiles, such as "6.2x2.2".')
    inlay_gap_mm: float = Field(
        0.0, description="Gap around loose layers to press into the base, such as 0.15."
    )
    bed: str | None = Field(None, description='Printer size for "auto", such as "220x220x250".')
    use_cache: bool = Field(True, description="False requests fresh map data.")
    dry_run: bool = Field(
        False, description="Load the data and report scale, size and buildings without a model."
    )


class PlaceMatch(BaseModel):
    """Match for a place name."""

    name: str
    lat: float
    lon: float
    osm_id: str | None


class ModelFile(BaseModel):
    """File that a job has written."""

    name: str
    size_bytes: int
    url: str


class ModelJob(BaseModel):
    """State of a build."""

    id: str
    status: Status
    step: str | None = Field(description="What a running build is doing.")
    error: str | None = Field(description="Why a build failed.")
    area_place: PlaceMatch | None = Field(description="The place that matched area_name.")
    files: list[ModelFile]
    result: dict[str, Any] | None = Field(description="Mesh metrics and building counts.")


class Health(BaseModel):
    """State of the server."""

    status: Literal["ok"] = "ok"
    version: str = __version__
    max_radius_m: float = Field(description="Largest radius that the server accepts.")


class _ValidError(Exception):
    """Ends a check once every option has been accepted."""


class _QueueFullError(Exception):
    """Raised when too many builds are waiting."""


@dataclass(slots=True)
class _Job:
    id: str
    folder: Path
    options: dict[str, Any]
    place: core.Place | None
    status: Status = "queued"
    step: str | None = None
    error: str | None = None
    # Size in bytes by name. The files can be deleted while a request looks at the job.
    files: dict[str, int] = field(default_factory=dict)
    result: dict[str, Any] | None = None


class _Jobs:
    """Runs builds one after another and keeps the files of the latest ones."""

    def __init__(self, max_radius_m: float, limits: Limits, build: Callable[..., Any]) -> None:
        self._max_radius_m = max_radius_m
        self._limits = limits
        self._build = build
        self._root = Path(tempfile.mkdtemp(prefix="skyline-3d-api-")).resolve()
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="build")
        self._lock = threading.Lock()
        self._jobs: dict[str, _Job] = {}
        self._closing = False

    def close(self) -> None:
        """Stop the running build and delete every file."""
        self._closing = True
        self._worker.shutdown(wait=True, cancel_futures=True)
        shutil.rmtree(self._root, ignore_errors=True)

    def add(self, request: ModelRequest) -> _Job:
        """Check the options and queue a build. Raises an expected error if they are wrong."""
        number = uuid.uuid4().hex
        folder = self._root / number
        (folder / "files").mkdir(parents=True)
        try:
            place, options = _build_options(request, folder)
            _check(options, self._max_radius_m)
            job = _Job(number, folder, options, place)
            with self._lock:
                if self._closing:
                    raise StoppedError
                waiting = [other for other in self._jobs.values() if other.status == "queued"]
                if len(waiting) >= MAX_WAITING:
                    raise _QueueFullError
                self._jobs[number] = job
                self._worker.submit(self._run, job)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return job

    def get(self, number: str) -> _Job | None:
        with self._lock:
            return self._jobs.get(number)

    def remove(self, job: _Job) -> None:
        """Delete a job and its files, and stop it if it runs."""
        with self._lock:
            self._jobs.pop(job.id, None)
            running = job.status == "running"
        # The worker ends a running build first and deletes its folder then.
        if not running:
            shutil.rmtree(job.folder, ignore_errors=True)

    def _run(self, job: _Job) -> None:
        with self._lock:
            # The job was deleted while it was waiting.
            if job.id not in self._jobs:
                return
            job.status = "running"

        def step(text: str) -> None:
            job.step = text

        status: Status = "failed"
        try:
            job.result = worker.run(
                _build_files,
                self._build,
                job.options,
                limits=self._limits,
                on_step=step,
                stopped=lambda: self._closing or job.id not in self._jobs,
            )
            written = sorted((job.folder / "files").iterdir())
            job.files = {path.name: path.stat().st_size for path in written}
            status = "done"
        except StoppedError:
            job.error = "The server was stopped."
        except TaskError as exc:
            job.error = _message(exc, job.options)
        except Exception:
            logger.exception("Build %s failed unexpectedly", job.id)
            job.error = "Unexpected error. The log of the server has the details."
        job.step = None
        with self._lock:
            job.status = status
            deleted = job.id not in self._jobs
            finished = [
                other for other in self._jobs.values() if other.status in ("done", "failed")
            ]
            expired = finished[:-MAX_FINISHED] if MAX_FINISHED > 0 else finished
            for old in expired:
                del self._jobs[old.id]
        for old in [*expired, job] if deleted else expired:
            shutil.rmtree(old.folder, ignore_errors=True)


def _build_files(
    build: Callable[..., core.BuildResult],
    options: dict[str, Any],
    progress: Callable[[str], None],
) -> dict[str, Any]:
    """Build a model in the process of a job. The whole result would be large to send back."""
    return _facts(build(**options, progress=progress))


def _build_options(request: ModelRequest, folder: Path) -> tuple[core.Place | None, dict[str, Any]]:
    """Turn a request into the arguments of build_model(), with every path inside the folder."""
    options = request.model_dump(exclude={"format", "preview", "area_name", "route"})
    options["out"] = folder / "files" / f"city.{request.format}"
    if request.preview is not None:
        options["preview"] = folder / "files" / f"preview.{request.preview}"
    if request.route is not None:
        options["route"] = folder / "route.gpx"
        options["route"].write_text(request.route, encoding="utf-8")
    if request.area_name is None:
        return None, options
    if request.area is not None:
        raise ValueError("Use either area or area_name, not both.")
    if (
        request.lat is not None
        or request.lon is not None
        or request.radius_m is not None
        or request.shape != "square"
    ):
        raise ValueError(
            "The area sets the center, the size and the outline of the plate. "
            "Use area_name without lat, lon, radius_m and shape."
        )
    if request.mode == "horizon":
        raise ValueError("Horizon mode has no city plate, so it cannot use area_name.")
    if (
        request.label is not None
        or request.sublabel is not None
        or request.north_arrow
        or request.scale_bar
    ):
        raise ValueError(
            "Text needs a frame with a named shape. Use area_name without label, sublabel, "
            "north_arrow and scale_bar."
        )
    match = core.find_area(request.area_name)
    options["area"] = match.outline
    return match.place, options


def _check(options: dict[str, Any], max_radius_m: float) -> None:
    """Raise a ValueError if a build would refuse the options. Downloads nothing."""

    def stop(text: str) -> None:
        raise _ValidError

    # build_model() checks every option before it reports its first step.
    try:
        core.build_model(**{**options, "dry_run": True}, progress=stop)
    except _ValidError:
        pass
    except core.EXPECTED_ERRORS as exc:
        raise ValueError(_message(exc, options)) from exc
    radius_m = options["radius_m"] or DEFAULT_RADIUS_M
    if options["area"] is not None:
        radius_m = read_area(options["area"], rotate_deg=options["rotate_deg"]).radius_m
    if radius_m > max_radius_m:
        raise ValueError(
            f"The area is too large for this server: its radius is {radius_m:.0f} m, "
            f"and {max_radius_m:.0f} m is allowed."
        )


def _message(exc: Exception, options: dict[str, Any]) -> str:
    """Text of an error without the folder of the job, which is no business of a client."""
    return str(exc).replace(f"{options['out'].parent.parent}{os.sep}", "")


def _facts(result: core.BuildResult) -> dict[str, Any]:
    tiles = [_metrics(tile) | {"file": Path(tile.path or "").name} for tile in result.tiles]
    inlays = [_metrics(inlay) | {"file": Path(inlay.path or "").name} for inlay in result.inlays]
    layout = result.layout
    return {
        **({} if result.built is None else _metrics(result.built)),
        **result.facts(),
        "scale": round(result.scale, 1),
        "size_mm": result.size_mm,
        "tile_grid": None if layout is None else (layout.columns, layout.rows),
        "tiles": tiles,
        "inlays": inlays,
        "map_credit": OSM_CREDIT,
    }


def _metrics(report: core.MeshReport) -> dict[str, Any]:
    """Metrics of a mesh without its path, which means nothing to a client."""
    return {name: value for name, value in report.to_dict().items() if name != "path"}


async def _save_upload(request: Request, path: Path) -> None:
    """Write the body of a request to a file, and stop when it is too large."""
    size = 0
    with path.open("wb") as file:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    413, f"The file is larger than {MAX_UPLOAD_BYTES // 1_000_000} MB."
                )
            file.write(chunk)


def _inspect(path: Path, bed: str | None, limits: Limits) -> dict[str, Any]:
    """Measure an uploaded file. Raises a ValueError if it cannot be read."""
    try:
        size = None if bed is None else parse_bed(bed)
        if zipfile.is_zipfile(path):
            try:
                with zipfile.ZipFile(path) as archive:
                    unpacked = sum(entry.file_size for entry in archive.infolist())
            except Exception as exc:  # A damaged archive raises many types, like a damaged mesh.
                raise ValueError(f"Could not read the 3MF file: {exc}") from exc
            if unpacked > MAX_UNPACKED_BYTES:
                raise ValueError("The 3MF file is too large when it is unpacked.")
        measured: dict[str, Any] = worker.run(_measure_file, path, size, limits=limits)
    except (TaskError, *core.EXPECTED_ERRORS) as exc:
        raise ValueError(str(exc).replace(f"{path.parent}{os.sep}", "")) from exc
    return measured


def _measure_file(
    path: Path, bed: tuple[float, float, float] | None, progress: Callable[[str], None]
) -> dict[str, Any]:
    """Measure a file in a process of its own, because it can come from anyone."""
    report, checks = core.inspect_print(path, allow_non_manifold=True, bed=bed)
    return {**_metrics(report), "print": checks.to_dict()}


class _BodyLimit:
    """Refuses requests whose body is too large, before it is kept in memory."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Uploads go to a file and are counted there.
        if scope["type"] != "http" or scope["path"] == "/inspect":
            await self._app(scope, receive, send)
            return
        size = 0

        async def counted() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_REQUEST_BYTES:
                raise HTTPException(
                    413, f"The request is larger than {MAX_REQUEST_BYTES // 1_000_000} MB."
                )
            return message

        await self._app(scope, counted, send)


def _chunks(file: BinaryIO) -> Iterator[bytes]:
    with file:
        while chunk := file.read(CHUNK_BYTES):
            yield chunk


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, PlaceNotFoundError):
        return HTTPException(404, str(exc))
    # The project raises ValueError for wrong input. Everything else comes from another server.
    return HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))


def create_app(
    allowed_hosts: Sequence[str] = LOCAL_HOSTS,
    max_radius_m: float = MAX_RADIUS_M,
    limits: Limits | None = None,
    build: Callable[..., core.BuildResult] = core.build_model,
) -> FastAPI:
    """Return the application. It answers only requests that name one of the hosts.

    Build is called in a new process with the arguments of build_model(), so it must be a
    function of a module.
    """
    if not math.isfinite(max_radius_m) or max_radius_m <= 0.0:
        raise ValueError("The maximum radius must be a finite value above 0.")
    limits = limits or Limits(MAX_MINUTES * 60.0, MAX_MEMORY_MB)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.jobs = _Jobs(max_radius_m, limits, build)
        try:
            yield
        finally:
            app.state.jobs.close()

    # Large files need much memory, so they are measured one after another.
    one_at_a_time = CapacityLimiter(1)
    uploads = 0
    app = FastAPI(
        title="skyline-3d",
        version=__version__,
        summary="Build 3D printable city models from OpenStreetMap.",
        lifespan=lifespan,
    )
    # Without this check, a website could reach the local server through its own host name.
    app.add_middleware(_BodyLimit)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))

    def find_job(request: Request, model_id: str) -> _Job:
        job: _Job | None = request.app.state.jobs.get(model_id)
        if job is None:
            raise HTTPException(404, "Model not found. Only the latest models are kept.")
        return job

    def describe(request: Request, job: _Job) -> ModelJob:
        # The status is read first, because files and result are complete once it is "done".
        status = job.status
        files = [
            ModelFile(
                name=name,
                size_bytes=size,
                url=str(request.url_for("download_file", model_id=job.id, name=name)),
            )
            for name, size in (job.files.items() if status == "done" else ())
        ]
        return ModelJob(
            id=job.id,
            status=status,
            step=job.step,
            error=job.error,
            area_place=None if job.place is None else PlaceMatch(**asdict(job.place)),
            files=files,
            result=job.result if status == "done" else None,
        )

    @app.get("/", include_in_schema=False)
    def show_page() -> HTMLResponse:
        """Serve the page to choose an area on a map and build it."""
        page = PAGE.read_text(encoding="utf-8")
        return HTMLResponse(page, headers={"Content-Security-Policy": PAGE_POLICY})

    @app.get("/health")
    def health() -> Health:
        """Tell whether the server runs, and how large an area can be."""
        return Health(max_radius_m=max_radius_m)

    @app.get("/places")
    def find_place(name: str) -> PlaceMatch:
        """Look up a place name. Sends it to the public Nominatim server of OpenStreetMap."""
        try:
            return PlaceMatch(**asdict(core.find_place(name)))
        except core.EXPECTED_ERRORS as exc:
            raise _http_error(exc) from exc

    @app.post("/models", status_code=202)
    def create_model(options: ModelRequest, request: Request, response: Response) -> ModelJob:
        """Check the options and queue a build. Ask for its state until it is done or failed."""
        try:
            job = request.app.state.jobs.add(options)
        except _QueueFullError:
            raise HTTPException(
                503, "Too many builds are waiting. Try again later.", {"Retry-After": "60"}
            ) from None
        except StoppedError:
            raise HTTPException(503, "The server is shutting down.") from None
        except core.EXPECTED_ERRORS as exc:
            raise _http_error(exc) from exc
        response.headers["Location"] = str(request.url_for("read_model", model_id=job.id))
        return describe(request, job)

    @app.post("/inspect", openapi_extra=UPLOAD_BODY)
    async def inspect_file(
        request: Request, format: Literal["stl", "3mf"], bed: str | None = None
    ) -> dict[str, Any]:
        """Check an STL or 3MF file, sent as the body. Nothing is kept."""
        # A page of another website cannot send this type without asking the server first.
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != UPLOAD_TYPE:
            raise HTTPException(415, f"Send the file with the content type {UPLOAD_TYPE}.")
        nonlocal uploads
        if uploads >= MAX_UPLOADS:
            raise HTTPException(
                503, "Too many files are being checked. Try again later.", {"Retry-After": "10"}
            )
        uploads += 1
        try:
            with tempfile.TemporaryDirectory(prefix="skyline-3d-api-") as folder:
                path = Path(folder).resolve() / f"model.{format}"
                await _save_upload(request, path)
                return await to_thread.run_sync(_inspect, path, bed, limits, limiter=one_at_a_time)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            uploads -= 1

    @app.get("/models/{model_id}")
    def read_model(model_id: str, request: Request) -> ModelJob:
        """Return the state of a build, and its files and metrics once it is done."""
        return describe(request, find_job(request, model_id))

    @app.get("/models/{model_id}/files/{name}", response_class=StreamingResponse)
    def download_file(
        model_id: str, name: str, request: Request, view: bool = False
    ) -> StreamingResponse:
        """Download a file of a finished build, or view it in the browser."""
        job = find_job(request, model_id)
        if job.status != "done" or name not in job.files:
            raise HTTPException(404, "File not found.")
        # The file is opened before the answer starts, so deleting the job cannot break it off.
        try:
            file = (job.folder / "files" / name).open("rb")
        except FileNotFoundError:
            raise HTTPException(404, "File not found.") from None
        return StreamingResponse(
            _chunks(file),
            media_type=mimetypes.guess_type(name)[0] or "application/octet-stream",
            headers={
                "Content-Disposition": f'{"inline" if view else "attachment"}; filename="{name}"',
                "Content-Length": str(job.files[name]),
                "Content-Security-Policy": VIEW_POLICY,
            },
        )

    @app.delete("/models/{model_id}", status_code=204)
    def delete_model(model_id: str, request: Request) -> None:
        """Delete a build together with its files. A running one is stopped."""
        request.app.state.jobs.remove(find_job(request, model_id))

    return app


def main(argv: list[str] | None = None) -> None:
    """Run the server, or print its OpenAPI description."""
    parser = argparse.ArgumentParser(
        prog="skyline-3d-api", description="Serve the skyline-3d HTTP API."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Address to listen on.")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on.")
    parser.add_argument(
        "--allowed-host",
        action="append",
        metavar="NAME",
        help="Host name that clients use in the URL, repeatable (default: localhost, 127.0.0.1).",
    )
    parser.add_argument(
        "--max-radius",
        type=float,
        default=MAX_RADIUS_M,
        metavar="METERS",
        help="Refuse larger areas (default: %(default)g).",
    )
    parser.add_argument(
        "--max-minutes",
        type=float,
        default=MAX_MINUTES,
        help="Stop a build that takes longer (default: %(default)g).",
    )
    parser.add_argument(
        "--max-memory",
        type=int,
        default=MAX_MEMORY_MB,
        metavar="MB",
        help="Stop a build that needs more memory. Linux only (default: 4096 there).",
    )
    parser.add_argument("--openapi", action="store_true", help="Print the OpenAPI JSON and exit.")
    args = parser.parse_args(argv)
    try:
        limits = Limits(args.max_minutes * 60.0, args.max_memory)
        app = create_app(args.allowed_host or LOCAL_HOSTS, args.max_radius, limits)
    except ValueError as exc:
        parser.error(str(exc))
    if args.openapi:
        print(json.dumps(app.openapi(), indent=2))
        return
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
