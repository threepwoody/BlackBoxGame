"""Background websocket client for the pygame UI.

Pygame runs a synchronous event loop; websockets is asyncio. We bridge
them with a dedicated thread that owns an asyncio loop and two queues:
outgoing messages (main thread -> net thread) and incoming messages
(net thread -> main thread). The main loop drains ``poll()`` each frame
without ever blocking.
"""

from __future__ import annotations

import asyncio
import logging
import queue
import threading
from typing import Any, Dict, List, Optional

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

import protocol as proto


log = logging.getLogger("blackbox.client.net")


class NetClient:
    """Non-blocking websocket client with a ``poll()`` API for the UI."""

    def __init__(self, url: str):
        self.url = url
        self._out: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()
        self._in: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._thread = threading.Thread(
            target=self._run, name="blackbox-net", daemon=True,
        )
        self._connected = threading.Event()
        self._closed = threading.Event()
        self._error: Optional[str] = None
        self._thread.start()

    # ---- main-thread API ----

    def send(self, msg: Dict[str, Any]) -> None:
        if self._closed.is_set():
            return
        self._out.put(msg)

    def poll(self) -> List[Dict[str, Any]]:
        """Drain all incoming messages (non-blocking)."""
        out = []
        while True:
            try:
                out.append(self._in.get_nowait())
            except queue.Empty:
                return out

    @property
    def connected(self) -> bool:
        return self._connected.is_set() and not self._closed.is_set()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    @property
    def error(self) -> Optional[str]:
        return self._error

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._out.put(None)  # sentinel -> sender coroutine exits

    # ---- worker thread ----

    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception as e:            # surface in the UI
            self._error = f"{type(e).__name__}: {e}"
            log.exception("net thread crashed")
        finally:
            self._closed.set()

    async def _main(self) -> None:
        try:
            async with connect(self.url) as ws:
                self._connected.set()
                send_task = asyncio.create_task(self._sender(ws))
                recv_task = asyncio.create_task(self._receiver(ws))
                done, pending = await asyncio.wait(
                    {send_task, recv_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for t in pending:
                    t.cancel()
        except OSError as e:
            self._error = f"connect failed: {e}"
        except ConnectionClosed:
            pass

    async def _sender(self, ws) -> None:
        loop = asyncio.get_running_loop()
        while True:
            msg = await loop.run_in_executor(None, self._out.get)
            if msg is None:
                try:
                    await ws.close()
                except Exception:
                    pass
                return
            try:
                await ws.send(proto.encode(msg))
            except ConnectionClosed:
                return

    async def _receiver(self, ws) -> None:
        try:
            async for raw in ws:
                text = raw if isinstance(raw, str) else raw.decode()
                try:
                    self._in.put(proto.decode(text))
                except ValueError:
                    log.warning("bad server message: %r", text)
        except ConnectionClosed:
            pass
