# color_stream
A quick Python script to run another shell command, and split/color the
stdout/stderr streams green/red

## Story

While working with redirecting and assessing the output from another CLI tool,
I needed a way to see what was going to stderr, and what was going to stdout.

This tool highlights the two streams, in real time.

## Usage

```bash
pip install color_stream
## OR ##
uv tool install color_stream

color_stream '<another command here>'
## OR ##
python3 -m color_stream '<another command here>'

# Test it with the demo script in this repo:
color_stream python demo_1.py

# Test it with "ls" (success, and error with file that doesn't exist):
color_stream ls file_that_exists.txt file_that_does_not_exist.txt

# Pipe input to the command (interactive input works too):
echo hello | color_stream cat

# Print out the total bytes count statistics:
color_stream --stat python demo_1.py
```

## Limitations

- [ ] throughput speed is currently not benchmarked
- [ ] switching colors is not currently supported

## Development

```bash
uv run --extra dev pytest
uv run --extra dev ruff check .
uv run --extra dev ruff format .
uv run --extra dev pyright
```

### Releasing

1. Bump `__version__` in `src/color_stream/__init__.py`, and commit it.
2. Tag that commit with the same version, and push the tag:
   `git tag v1.2.3 && git push origin v1.2.3`

The `Release` workflow then runs CI, checks that the tag matches the version,
and publishes to PyPI using
[trusted publishing](https://docs.pypi.org/trusted-publishers/).
