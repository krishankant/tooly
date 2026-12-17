import socket
import threading
import time

import pytest
import uvicorn


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def http_url():
    """Serve MCPServer objects over Streamable HTTP on free ports; returns a function server -> URL."""
    running = []

    def serve(server) -> str:
        """`server` is an MCPServer, or a function URL -> MCPServer for servers that must know their own URL."""
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}/mcp"
        if callable(server) and not hasattr(server, "streamable_http_app"):
            server = server(url)
        uv = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), host="127.0.0.1",
                                           port=port, log_level="warning"))
        threading.Thread(target=uv.run, daemon=True).start()
        deadline = time.monotonic() + 10
        while not uv.started:
            if time.monotonic() > deadline:
                raise RuntimeError("test HTTP server did not start")
            time.sleep(0.02)
        running.append(uv)
        return url

    yield serve
    for uv in running:
        uv.should_exit = True
