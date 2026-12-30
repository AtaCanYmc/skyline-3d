"""One file with everything a build downloaded, so that the model can be built again later."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

FORMAT_KEY = "skyline_3d_data"
FORMAT_VERSION = 1


class DataFileError(ValueError):
    """Raised when a data file cannot be used for a build."""


class DataFile:
    """Returns saved downloads, and saves the ones that are missing.

    Unlike the cache, the entries do not depend on the text of a query. They stay valid when a
    later version asks the servers for more.
    """

    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        if path.suffix.lower() != ".json":
            raise DataFileError(f"Unsupported data file {path.name!r}. Expected a name with .json.")
        self._path = path
        self._read_only = read_only
        self._entries = self._read()
        self._pending: dict[str, Any] = {}

    def _read(self) -> dict[str, Any]:
        if not self._path.exists():
            return {}
        try:
            content = json.loads(self._path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise DataFileError(f"Data file {self._path} is damaged: {exc}") from exc
        # Never replace a file of another kind, such as a GeoJSON area.
        if not isinstance(content, dict) or content.get(FORMAT_KEY) != FORMAT_VERSION:
            raise DataFileError(
                f"{self._path} was not written by --data. Choose another file name."
            )
        return content

    def _write(self, entries: dict[str, Any]) -> None:
        """Add entries to the file, and keep what another DataFile has written meanwhile."""
        if self._read_only or not entries:
            return
        self._entries = {FORMAT_KEY: FORMAT_VERSION, **self._read(), **entries}
        # Replaced in one step, so that an interrupted run leaves no damaged file.
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._path.parent,
                prefix=f"{self._path.stem}.",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = Path(tmp.name)
                json.dump(self._entries, tmp, separators=(",", ":"))
            tmp_path.replace(self._path)
        except Exception:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            raise

    def save_pending(self) -> None:
        """Save the values that were requested with ``wait``."""
        self._write(self._pending)
        self._pending = {}

    def get(
        self,
        name: str,
        request: dict[str, Any],
        download: Callable[[], Any],
        *,
        is_complete: Callable[[Any], bool] = lambda value: True,
        wait: bool = False,
    ) -> Any:
        """Return the saved value of a request, or download and save it.

        With ``wait`` the value is saved by ``save_pending``. A place name needs this, because
        only the build finds out whether the place belongs to the saved map.
        """
        entry = self._entries.get(name)
        if entry is not None:
            if not isinstance(entry, dict) or "request" not in entry or "value" not in entry:
                raise DataFileError(f"Data file {self._path} has a damaged {name!r} entry.")
            if entry["request"] != request:
                raise DataFileError(
                    f"Data file {self._path} belongs to another area. Use another file for this "
                    "model, or delete the file to download the data again."
                )
            return entry["value"]
        value = download()
        if is_complete(value):
            entry = {name: {"request": request, "value": value}}
            if wait:
                self._pending.update(entry)
            else:
                self._write(entry)
        return value
