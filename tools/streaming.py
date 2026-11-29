"""Run commands while forwarding and retaining their output."""

from __future__ import annotations

import locale
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
from typing import BinaryIO, Mapping


def working(message: str) -> None:
    """Write progress that should remain in the live stream, not final output."""
    print(f"//{message}", flush=True)


def run_streamed(
    command: list[str],
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    sys.stdout.flush()
    sys.stderr.flush()
    stdout_destination = sys.stdout.buffer
    stderr_destination = sys.stderr.buffer
    process = subprocess.Popen(
        command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    assert process.stdout is not None and process.stderr is not None
    stdout = bytearray()
    stderr = bytearray()
    errors: list[OSError] = []

    def forward(source: BinaryIO, destination: BinaryIO, captured: bytearray) -> None:
        try:
            while chunk := os.read(source.fileno(), 8192):
                captured.extend(chunk)
                try:
                    destination.write(b"//" + chunk)
                    destination.flush()
                except OSError as error:
                    errors.append(error)
                    while chunk := os.read(source.fileno(), 8192):
                        captured.extend(chunk)
                    return
        except OSError as error:
            errors.append(error)
        finally:
            source.close()

    threads = (
        Thread(target=forward, args=(process.stdout, stdout_destination, stdout)),
        Thread(target=forward, args=(process.stderr, stderr_destination, stderr)),
    )
    for thread in threads:
        thread.start()
    try:
        returncode = process.wait(timeout=timeout)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        for thread in threads:
            thread.join()
    if errors:
        raise errors[0]

    encoding = "utf-8" if sys.flags.utf8_mode else locale.getpreferredencoding(False)

    def text(data: bytearray) -> str:
        return data.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")

    return subprocess.CompletedProcess(command, returncode, text(stdout), text(stderr))
