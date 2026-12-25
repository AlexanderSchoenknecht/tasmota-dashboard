"""Small JSON files that several processes share (dashboard, logger, MCP server)."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from filelock import FileLock

from . import config


def read_json(path: Path, default: Callable[[], Any]) -> Any:
    """The file's content, or default() when it does not exist. A damaged file raises,
    so it is never overwritten with an empty one."""
    if not path.exists():
        return default()
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def update_json(path: Path, default: Callable[[], Any]) -> Iterator[Any]:
    """Load, change, save under a lock. The file is replaced in one step, so a crash
    leaves the old version intact. Nothing is saved when the body raises."""
    config.private_folder()
    with FileLock(str(path) + ".lock", timeout=10):
        data = read_json(path, default)
        yield data
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
