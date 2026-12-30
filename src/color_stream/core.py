"""core.py is the main tool definition."""

import contextlib
import os
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import IO, Any, NoReturn

from . import __version__

# ANSI escape codes
RED = "\033[91m"
GREEN = "\033[92m"
RESET = "\033[0m"

READ_SIZE_BYTES: int = 64 * 1024


@dataclass
class _StreamStats:
    """Totals for one stream."""

    total_bytes: int = 0
    activations: int = 0


def _write_all(fd: int, data: bytes) -> None:
    """Write all of `data`, as `os.write` may only write part of it."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def _forward_stream(
    source: IO[bytes],
    dest_fd: int,
    color: str,
    write_lock: threading.Lock,
    stats: _StreamStats,
) -> None:
    """Copy `source` to `dest_fd` until end-of-file, coloring each chunk."""
    # Closing `source` on exit means that, if our own output is closed early
    # (e.g., piped to `head`), the command gets a broken pipe and can't hang.
    with source, contextlib.suppress(BrokenPipeError):
        while chunk := os.read(source.fileno(), READ_SIZE_BYTES):
            stats.total_bytes += len(chunk)
            stats.activations += 1
            with write_lock:
                _write_all(dest_fd, color.encode() + chunk + RESET.encode())


def _print_stats(stdout: _StreamStats, stderr: _StreamStats) -> None:
    lines = ["==== color_stream statistics (approx.) ===="]
    for name, stats in (("stdout", stdout), ("stderr", stderr)):
        lines += [
            f"Total {name} bytes: {stats.total_bytes:,}",
            f"Total {name} activations: {stats.activations:,}",
        ]
    print("\n".join(lines), file=sys.stderr)


def run_command_with_colored_streams(
    command: str, *, enable_byte_count_log_at_end: bool
) -> NoReturn:
    """Run the given command, coloring the streams.

    Exits with the command's exit code, or 128 + N if signal N killed it.
    """
    process = subprocess.Popen(  # noqa: S602
        command,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=None,  # Inherit, so the command reads our stdin directly.
    )

    def signal_handler(sig_num: int, _frame: Any) -> None:  # noqa: ANN401
        """Pass signals received by the parent process to the child process.

        Exits the parent process with the appropriate signal code.

        """
        with contextlib.suppress(ProcessLookupError):
            os.kill(process.pid, sig_num)
        sys.exit(128 + sig_num)

    signals_to_pass = [signal.SIGINT, signal.SIGTERM]

    # SIGHUP doesn't exist on Windows. Skip it if it's unavailable.
    with contextlib.suppress(AttributeError):
        signals_to_pass.append(signal.SIGHUP)

    for sig in signals_to_pass:
        signal.signal(sig, signal_handler)

    write_lock = threading.Lock()
    stdout_stats = _StreamStats()
    stderr_stats = _StreamStats()

    # Daemon threads, so that the signal handler can exit immediately.
    threads = [
        threading.Thread(
            target=_forward_stream,
            args=(source, dest.fileno(), color, write_lock, stats),
            daemon=True,
        )
        for source, dest, color, stats in (
            (process.stdout, sys.stdout, GREEN, stdout_stats),
            (process.stderr, sys.stderr, RED, stderr_stats),
        )
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        # Use a timeout, as an indefinite join blocks Ctrl+C on Windows.
        while thread.is_alive():
            thread.join(timeout=0.1)

    return_code = process.wait()

    if enable_byte_count_log_at_end:
        _print_stats(stdout_stats, stderr_stats)

    # Popen reports "killed by signal N" as -N. Use the shell convention.
    sys.exit(128 - return_code if return_code < 0 else return_code)


def main() -> None:
    """Run the main entry point."""
    usage_str = "Usage: python -m color_stream [optional: --stat] '<command>'"

    if len(sys.argv) <= 1:
        print(usage_str)
        sys.exit(1)

    elif len(sys.argv) == 2:
        if sys.argv[1] in ("-h", "--help"):
            print(usage_str)
            sys.exit(0)
        elif sys.argv[1] in ("-v", "--version"):
            print(f"color_stream {__version__}")
            sys.exit(0)

    if sys.argv[1] in ("--stat", "--stats"):
        enable_byte_count_log_at_end = True
        command_parts = sys.argv[2:]
    else:
        enable_byte_count_log_at_end = False
        command_parts = sys.argv[1:]

    if not command_parts:
        print(usage_str)
        sys.exit(1)

    # Join the command arguments.
    command = " ".join(command_parts)
    run_command_with_colored_streams(
        command,
        enable_byte_count_log_at_end=enable_byte_count_log_at_end,
    )


if __name__ == "__main__":
    main()
