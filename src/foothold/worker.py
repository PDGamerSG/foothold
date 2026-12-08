"""One thread that owns the read-only store connections of a server.

Relate connections are thread-affine: a connection only answers on the thread that
opened it. A server that handles requests on an event loop or a thread pool therefore
sends every store read to one dedicated thread, which opens the scan store (and, if
given, a history store) read-only once and keeps them open for the life of the server.
Reads are short and run one at a time.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, TypeVar

import relate

T = TypeVar("T")


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class StoreWorker:
    """Run functions of open read-only stores on the one thread that owns them.

    `call(fn, *args)` runs fn(scan_db, *args). With store="history" it runs
    fn(history_db, *args), and with store="both" fn(scan_db, history_db_or_None, *args).
    """

    def __init__(self, path: str | Path, *, history: str | Path | None = None) -> None:
        self.path = Path(path).resolve()
        self.history_path = Path(history).resolve() if history else None
        for p in (self.path, self.history_path):
            if p is not None and not p.exists():
                raise FileNotFoundError(f"no store at {p}")
        self.sha256 = file_sha256(self.path)
        self.history_sha256 = file_sha256(self.history_path) if self.history_path else None
        self._dbs: dict[str, relate.Database] = {}
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="foothold-store")
        try:
            self._pool.submit(self._open).result()  # fail now if a store cannot be opened
        except BaseException:
            self.close()
            raise

    @property
    def has_history(self) -> bool:
        return self.history_path is not None

    def _open(self) -> None:
        self._dbs["scan"] = relate.Database(str(self.path), read_only=True)
        if self.history_path is not None:
            self._dbs["history"] = relate.Database(str(self.history_path), read_only=True)

    def _call(self, fn: Callable[..., T], store: str, args: tuple, kwargs: dict) -> T:
        if store == "both":
            return fn(self._dbs["scan"], self._dbs.get("history"), *args, **kwargs)
        if store not in self._dbs:
            raise LookupError(f"no {store} store is open")
        return fn(self._dbs[store], *args, **kwargs)

    def run(self, fn: Callable[..., T], *args: Any, store: str = "scan", **kwargs: Any) -> T:
        """fn(db, *args, **kwargs) on the store thread; blocks until it returns."""
        return self._pool.submit(self._call, fn, store, args, kwargs).result()

    async def call(self, fn: Callable[..., T], *args: Any, store: str = "scan", **kwargs: Any) -> T:
        """fn(db, *args, **kwargs) on the store thread, awaited without blocking the loop."""
        future = self._pool.submit(self._call, fn, store, args, kwargs)
        return await asyncio.wrap_future(future)

    def close(self) -> None:
        def shut() -> None:
            for db in self._dbs.values():
                db.close()
            self._dbs.clear()

        try:
            self._pool.submit(shut).result()
        finally:
            self._pool.shutdown(wait=True)
