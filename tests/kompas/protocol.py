"""Read a bounded experiment from the plugin trace, including one rollover."""
from pathlib import Path


def watch(path: Path):
    try:
        initial = path.stat()
    except FileNotFoundError:
        initial = None

    def messages():
        previous = path.with_suffix(".old.log")
        try:
            now = path.stat()
            rotated = initial and now.st_ino != initial.st_ino
            first = previous if rotated else path
            if rotated and previous.stat().st_ino != initial.st_ino:
                raise RuntimeError("Test spans multiple logs")
            with first.open("rb") as stream:
                if initial:
                    stream.seek(initial.st_size)
                data = stream.read()
            if rotated:
                data += path.read_bytes()
            return data.decode("utf-8","replace")
        except FileNotFoundError:
            # The plugin can be between the rename and the first new entry.
            return ""
    return messages
