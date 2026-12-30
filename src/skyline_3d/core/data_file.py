"""One file with everything a build downloaded, so that the model can be built again later."""

from __future__ import annotations

import json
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
        self._entries: dict[str, Any] = {}
        if not path.exists():
            return
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise DataFileError(f"Data file {path} is damaged: {exc}") from exc
        # Never replace a file of another kind, such as a GeoJSON area.
        if not isinstance(content, dict) or content.get(FORMAT_KEY) != FORMAT_VERSION:
            raise DataFileError(f"{path} was not written by --data. Choose another file name.")
        self._entries = content

    def get(
        self,
        name: str,
        request: dict[str, Any],
        download: Callable[[], Any],
        *,
        is_complete: Callable[[Any], bool] = lambda value: True,
    ) -> Any:
        """Return the saved value of a request, or download and save it."""
        entry = self._entries.get(name)
        if entry is not None:
            if entry["request"] != request:
                raise DataFileError(
                    f"Data file {self._path} belongs to another area. Use another file for this "
                    "model, or delete the file to download the data again."
                )
            return entry["value"]
        value = download()
        if not self._read_only and is_complete(value):
            self._entries = {
                FORMAT_KEY: FORMAT_VERSION,
                **self._entries,
                name: {"request": request, "value": value},
            }
            # Replaced in one step, so that an interrupted run leaves no damaged file.
            self._path.parent.mkdir(parents=True, exist_ok=True)
            partial = self._path.with_suffix(".json.tmp")
            partial.write_text(json.dumps(self._entries, separators=(",", ":")), encoding="utf-8")
            partial.replace(self._path)
        return value
