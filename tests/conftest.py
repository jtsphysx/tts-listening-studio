import pytest
import threading
from http.server import HTTPServer
from web_server import TTSStudioRequestHandler


@pytest.fixture(scope="session")
def local_server():
    server = HTTPServer(("127.0.0.1", 0), TTSStudioRequestHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()
