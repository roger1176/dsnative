"""Entrypoint for the bridge controlled by the desktop process."""

import asyncio
from contextlib import suppress
import os
import sys
from threading import Event, Thread

from .session_status import Phase, Status


def watch_parent(fd, stopped):
    pending = b""
    try:
        while chunk := os.read(fd, 1024):
            lines = (pending + chunk).split(b"\n")
            pending = lines.pop()[-16:]
            if any(line.strip() == b"stop" for line in lines):
                break
    except OSError:
        pass
    finally:
        stopped.set()


async def supervise(operation, stopped, emit):
    task = asyncio.create_task(operation)
    try:
        while not task.done() and not stopped.is_set():
            await asyncio.sleep(.12)
        if not task.done():
            emit(Status(Phase.STOPPING))
            task.cancel()
        # A failure racing with a stop still needs to be reported.
        with suppress(asyncio.CancelledError):
            await task
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


def run_worker(hid, options, connect):
    stopped = Event()
    channel_open = True

    def emit(status):
        nonlocal channel_open
        if not channel_open:
            return
        try:
            print(status.encode(), flush=True)
        except OSError:
            channel_open = False
            stopped.set()

    Thread(target=watch_parent, args=(sys.stdin.fileno(), stopped), daemon=True).start()
    try:
        connect(hid, options, emit=emit, stopped=stopped)
    except (OSError, ValueError) as error:
        emit(Status(Phase.ERROR, detail=str(error)))
        return 1
    except ExceptionGroup as error:
        known, unexpected = error.split((OSError, ValueError))
        if unexpected is not None:
            raise unexpected
        messages = [str(item) for item in known.exceptions]
        emit(Status(Phase.ERROR, detail=" ".join(messages)))
        return 1
    emit(Status(Phase.STOPPED))
    return 0
