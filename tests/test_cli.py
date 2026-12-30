"""End-to-end tests, which run color_stream as a subprocess."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from typing import TYPE_CHECKING

import pytest

from color_stream import __version__
from color_stream.core import GREEN, RED, RESET

if TYPE_CHECKING:
    from pathlib import Path

COLOR_STREAM = [sys.executable, "-m", "color_stream"]

posix_only = pytest.mark.skipif(
    os.name != "posix", reason="Requires POSIX signals and shell"
)


def run(*args: str, stdin: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    """Run color_stream with the given arguments and input."""
    return subprocess.run(
        [*COLOR_STREAM, *args],
        input=stdin,
        capture_output=True,
        check=False,
        timeout=30,
    )


def python_command(tmp_path: Path, code: str) -> str:
    """Return a shell command which runs the given Python code."""
    script = tmp_path / "script.py"
    script.write_text(code, encoding="utf-8")
    return subprocess.list2cmdline([sys.executable, str(script)])


def strip_colors(data: bytes) -> bytes:
    """Remove the color codes which color_stream adds."""
    for code in (GREEN, RED, RESET):
        data = data.replace(code.encode(), b"")
    return data


def is_running(pid: int) -> bool:
    """Return whether a process with the given PID exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_colors_each_stream(tmp_path: Path) -> None:
    """Stdout is green, stderr is red, and they stay separate."""
    code = "import os; os.write(1, b'out'); os.write(2, b'err')"
    result = run(python_command(tmp_path, code))
    assert result.stdout == f"{GREEN}out{RESET}".encode()
    assert result.stderr == f"{RED}err{RESET}".encode()
    assert result.returncode == 0


def test_large_output_is_complete(tmp_path: Path) -> None:
    """No output is lost, on either stream."""
    code = (
        "import sys\n"
        "sys.stdout.buffer.write(b'o' * 20_000_000)\n"
        "sys.stderr.buffer.write(b'e' * 20_000_000)\n"
    )
    result = run(python_command(tmp_path, code))
    assert strip_colors(result.stdout) == b"o" * 20_000_000
    assert strip_colors(result.stderr) == b"e" * 20_000_000


def test_non_unicode_passthrough(tmp_path: Path) -> None:
    """Bytes which aren't valid UTF-8 are passed through unchanged."""
    code = "import os; os.write(1, bytes(range(128, 256)))"
    result = run(python_command(tmp_path, code))
    assert strip_colors(result.stdout) == bytes(range(128, 256))


def test_stdin_is_passed_through(tmp_path: Path) -> None:
    """The command can read all of color_stream's stdin, until EOF."""
    code = (
        "import shutil, sys\n"
        "shutil.copyfileobj(sys.stdin.buffer, sys.stdout.buffer)\n"
    )
    stdin = bytes(range(256)) * 10_000
    result = run(python_command(tmp_path, code), stdin=stdin)
    assert strip_colors(result.stdout) == stdin


@posix_only
def test_interactive_stdin() -> None:
    """The command sees the terminal, and can prompt for input."""
    import pty  # noqa: PLC0415 (unavailable on Windows)

    terminal, stdin = pty.openpty()
    try:
        with subprocess.Popen(
            [*COLOR_STREAM, "test -t 0 && echo ready; read x; echo got $x"],
            stdin=stdin,
            stdout=subprocess.PIPE,
        ) as process:
            assert process.stdout is not None
            assert strip_colors(process.stdout.readline()) == b"ready\n"
            os.write(terminal, b"hello\n")
            output, _ = process.communicate(timeout=10)
        assert strip_colors(output) == b"got hello\n"
    finally:
        os.close(terminal)
        os.close(stdin)


def test_exit_code() -> None:
    """The exit code of the command is passed through."""
    assert run("exit 3").returncode == 3


def test_stat(tmp_path: Path) -> None:
    """--stat reports the byte counts."""
    code = "import os; os.write(1, b'x' * 1234)"
    result = run("--stat", python_command(tmp_path, code))
    assert b"Total stdout bytes: 1,234" in result.stderr
    assert b"Total stderr bytes: 0" in result.stderr


def test_version() -> None:
    """--version prints the version."""
    result = run("--version")
    assert result.stdout.decode().strip() == f"color_stream {__version__}"


@pytest.mark.parametrize("args", [(), ("--stat",)])
def test_missing_command(args: tuple[str, ...]) -> None:
    """Usage is shown if there's no command to run."""
    result = run(*args)
    assert result.stdout.startswith(b"Usage:")
    assert result.returncode == 1


@posix_only
def test_exit_code_when_command_is_killed() -> None:
    """A command killed by a signal gives 128 + the signal number."""
    assert run("kill -TERM $$").returncode == 128 + signal.SIGTERM


@posix_only
def test_signal_is_forwarded() -> None:
    """Signals sent to color_stream stop the command."""
    with subprocess.Popen(
        [*COLOR_STREAM, "echo $$; exec sleep 30"], stdout=subprocess.PIPE
    ) as process:
        assert process.stdout is not None
        child_pid = int(strip_colors(process.stdout.readline()))
        process.terminate()
        assert process.wait(timeout=10) == 128 + signal.SIGTERM

    # The orphaned command is reaped by init, which may take a moment.
    deadline = time.monotonic() + 10
    while is_running(child_pid):
        assert time.monotonic() < deadline, "The command is still running"
        time.sleep(0.05)


@posix_only
def test_closed_output_does_not_hang() -> None:
    """The command is stopped if color_stream's output is closed early."""
    with subprocess.Popen(
        [*COLOR_STREAM, "yes"], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as process:
        assert process.stdout is not None
        assert process.stderr is not None
        process.stdout.read(10)
        process.stdout.close()
        try:
            process.wait(timeout=10)
        finally:
            process.kill()
        assert b"Traceback" not in process.stderr.read()
