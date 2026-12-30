"""Runs one task of the HTTP API in a process of its own, with limits for time and memory."""

from __future__ import annotations

import logging
import math
import multiprocessing
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from typing import Any

from skyline_3d.core import EXPECTED_ERRORS

logger = logging.getLogger(__name__)

# Only Linux applies a limit to the memory that a process really uses.
MEMORY_LIMIT_SUPPORTED = sys.platform == "linux"
# A process with the libraries and their threads needs almost this much for the smallest model.
MIN_MEMORY_MB = 1024
_POLL_SECONDS = 0.2


@dataclass(frozen=True, slots=True)
class Limits:
    """What one task may use. None is no limit."""

    seconds: float | None = None
    memory_mb: int | None = None

    def __post_init__(self) -> None:
        if self.seconds is not None and not (math.isfinite(self.seconds) and self.seconds > 0.0):
            raise ValueError("The time limit must be a finite value above 0.")
        if self.memory_mb is None:
            return
        if not MEMORY_LIMIT_SUPPORTED:
            raise ValueError("A memory limit needs Linux, for example in a container.")
        if self.memory_mb < MIN_MEMORY_MB:
            raise ValueError(f"The memory limit must be {MIN_MEMORY_MB} MB or more.")


class StoppedError(Exception):
    """Raised when the caller no longer wants the result."""


class TaskError(Exception):
    """Raised when a task fails. The text is meant for the client."""


def run(
    task: Callable[..., Any],
    *args: Any,
    limits: Limits,
    on_step: Callable[[str], None] | None = None,
    stopped: Callable[[], bool] = lambda: False,
) -> Any:
    """Call task(*args, progress) in a new process and return its result.

    The task must be a function of a module, and its arguments and result must be picklable.
    """
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_child, args=(sender, limits.memory_mb, task, args), daemon=True
    )
    process.start()
    # Only the child holds the other end now, so its death ends the wait below.
    sender.close()
    deadline = None if limits.seconds is None else time.monotonic() + limits.seconds
    try:
        while True:
            if stopped():
                raise StoppedError
            if deadline is not None and time.monotonic() > deadline:
                raise TaskError(
                    f"Stopped after {limits.seconds:g} seconds, the limit of this server. "
                    "Try a smaller area."
                )
            wait = (
                _POLL_SECONDS
                if deadline is None
                else max(0.0, min(_POLL_SECONDS, deadline - time.monotonic()))
            )
            if not receiver.poll(wait):
                continue
            try:
                kind, value = receiver.recv()
            except EOFError:
                process.join()
                logger.error("A task ended with exit code %s", process.exitcode)
                raise TaskError(_no_memory(limits, sure=False)) from None
            if kind == "step":
                if on_step is not None:
                    on_step(value)
            elif kind == "done":
                return value
            elif kind == "memory":
                raise TaskError(_no_memory(limits, sure=True))
            else:
                raise TaskError(value)
    finally:
        receiver.close()
        # A finished task has nothing left to do, and an unwanted one ends at once.
        process.terminate()
        process.join(5)
        if process.is_alive():
            process.kill()
            process.join()
        process.close()


def _no_memory(limits: Limits, *, sure: bool) -> str:
    allowed = "" if limits.memory_mb is None else f" This server allows {limits.memory_mb} MB."
    reason = "Not enough memory." if sure else "The process ended early, often for lack of memory."
    return f"{reason}{allowed} Try a smaller area."


def _child(
    sender: Connection, memory_mb: int | None, task: Callable[..., Any], args: tuple[Any, ...]
) -> None:
    # Ctrl+C reaches the whole group. The server ends this process itself.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        if memory_mb is not None:
            _limit_memory(memory_mb)
        message = ("done", task(*args, lambda text: sender.send(("step", text))))
    except MemoryError:
        message = ("memory", None)
    except EXPECTED_ERRORS as exc:
        message = ("error", str(exc))
    except Exception:
        logger.exception("A task failed unexpectedly")
        message = ("error", "Unexpected error. The log of the server has the details.")
    sender.send(message)


def _limit_memory(memory_mb: int) -> None:
    if sys.platform == "linux":
        import resource

        size = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_DATA, (size, size))
