"""Direct TCP connection to Blender MCP addon for executing Python code."""

import socket
import json
import time
import logging

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 120


class BlenderConnection:
    """Manages a TCP connection to a Blender instance running the MCP addon."""

    def __init__(self, port: int = 9876, host: str = "localhost", label: str = ""):
        self.host = host
        self.port = port
        self.label = label or f"Blender@{port}"

    def execute(self, code: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
        """Execute Python code in Blender and return the result."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect((self.host, self.port))
            request = json.dumps({"type": "execute_code", "params": {"code": code}})
            sock.sendall(request.encode("utf-8"))

            data = b""
            while True:
                try:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                    try:
                        json.loads(data.decode("utf-8"))
                        break
                    except json.JSONDecodeError:
                        continue
                except socket.timeout:
                    break

            response = json.loads(data.decode("utf-8"))
            if response.get("status") == "error":
                err_msg = response.get("result", {}).get("error", "") or response.get("message", "unknown")
                raise RuntimeError(f"[{self.label}] Blender error: {err_msg}")
            return response
        except ConnectionRefusedError:
            raise ConnectionError(
                f"[{self.label}] Cannot connect to Blender at {self.host}:{self.port}. "
                "Is the MCP addon enabled?"
            )
        finally:
            sock.close()

    def execute_and_print(self, code: str, timeout: int = DEFAULT_TIMEOUT) -> str:
        """Execute code and return the printed output."""
        result = self.execute(code, timeout)
        output = result.get("result", {}).get("result", "")
        return output.strip()

    def ping(self) -> bool:
        """Check if the Blender instance is reachable."""
        try:
            result = self.execute("print('pong')", timeout=5)
            return "pong" in result.get("result", {}).get("result", "")
        except Exception:
            return False


# Pre-configured connections
project_a = BlenderConnection(port=9876, label="ProjectA")
project_b = BlenderConnection(port=9877, label="ProjectB")
