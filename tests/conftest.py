import httpx
import pytest

from wheel_visualizer_mcp.server import create_server

JOB = "AbCdEfGhIjKlMnOpQrStUv"
KEY = "test-app-89314"
PROVIDER = "test-provider-80217"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.delenv("VISUALIZER_DATA_DIR", raising=False)
    monkeypatch.setenv("WHEELSIZE_API_KEY", KEY)
    monkeypatch.setenv("VISUALIZER_API_BASE_URL", "https://api.example.test")
    for name in ("VISUALIZER_OPENAI_API_KEY", "VISUALIZER_GEMINI_API_KEY", "VISUALIZER_IMAGE_DIR"):
        monkeypatch.delenv(name, raising=False)
    requests = []

    def build(handler):
        def handle(request):
            requests.append(request)
            return handler(request)

        return create_server(transport=httpx.MockTransport(handle))

    build.requests = requests
    return build
