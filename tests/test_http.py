"""A loopback gateway exercises real httpx/httpcore logging over stdio."""

import asyncio
import os
import shutil

from conftest import KEY, PROVIDER
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from test_byok import BYOK
from test_create import ATTEMPT, inputs


async def test_credentialed_redirect_fails_once_without_leaks(tmp_path):
    requests = []

    async def gateway(reader, writer):
        headers = await reader.readuntil(b"\r\n\r\n")
        requests.append(headers)
        writer.write(
            f"HTTP/1.1 307 Temporary Redirect\r\nLocation: /other?user_key={KEY}\r\n"
            f"X-Provider-API-Key: {PROVIDER}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n".encode()
        )
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    log = tmp_path / "debug.log"
    async with await asyncio.start_server(gateway, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        env = {
            "VISUALIZER_API_BASE_URL": f"http://127.0.0.1:{port}",
            "WHEELSIZE_API_KEY": KEY,
            "VISUALIZER_GEMINI_API_KEY": PROVIDER,
            "FASTMCP_LOG_LEVEL": "DEBUG",
            "PATH": os.environ["PATH"],
        }
        async with Client(
            StdioTransport(shutil.which("wheel-visualizer-mcp"), [], env=env, log_file=log)
        ) as client:
            reply = await client.call_tool(BYOK, {**inputs(), "provider": "gemini"}, raise_on_error=False)
            assert reply.is_error and ATTEMPT in str(reply.content)
    (headers,) = requests
    assert b"POST /v2/visualizer/byok/renders/" in headers
    for key in (KEY, PROVIDER):
        assert key.encode() in headers
        assert key not in log.read_text() + str(reply.content)
