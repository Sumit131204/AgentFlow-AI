import socket
import struct
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from wait_for_chroma import main, wait_for_chroma


def result(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, stdout, stderr)


RUNNING = result(stdout='{"Running": true}')
EXITED = result(stdout='{"Running": false, "ExitCode": 137}')


class ChromaReadinessTests(unittest.TestCase):
    def test_real_connection_reset_then_heartbeat(self) -> None:
        original_run = subprocess.run
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(5)
            port = listener.getsockname()[1]
            paths = []

            def serve() -> None:
                for attempt in range(2):
                    connection, _ = listener.accept()
                    with connection:
                        connection.settimeout(5)
                        request = b""
                        while b"\r\n\r\n" not in request:
                            chunk = connection.recv(4096)
                            if not chunk:
                                break
                            request += chunk
                        paths.append(request.split(b"\r\n")[0])
                        if attempt == 0:
                            linger = "hh" if sys.platform == "win32" else "ii"
                            connection.setsockopt(
                                socket.SOL_SOCKET,
                                socket.SO_LINGER,
                                struct.pack(linger, 1, 0),
                            )
                        else:
                            connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            codes = []

            def run(command, **kwargs):
                if command[0] == "docker":
                    return RUNNING
                response = original_run(command, **kwargs)
                codes.append(response.returncode)
                return response

            with (
                patch("wait_for_chroma.subprocess.run", side_effect=run),
                patch("wait_for_chroma.time.sleep"),
            ):
                wait_for_chroma("fixture", port, timeout=10)
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(codes, [56, 0])
            self.assertEqual(paths, [b"GET /api/v2/heartbeat HTTP/1.1"] * 2)

    def test_transient_refusal_and_timeout_are_retried(self) -> None:
        with (
            patch(
                "wait_for_chroma.subprocess.run",
                side_effect=[
                    RUNNING,
                    result(7, "000"),
                    RUNNING,
                    result(28, "000"),
                    RUNNING,
                    result(stdout="200"),
                ],
            ),
            patch("wait_for_chroma.time.sleep") as sleep,
        ):
            wait_for_chroma("fixture", 8001)
        self.assertEqual(sleep.call_count, 2)

    def test_wrong_endpoint_does_not_pass_or_retry(self) -> None:
        with (
            patch(
                "wait_for_chroma.subprocess.run",
                side_effect=[RUNNING, result(22, "404")],
            ) as run,
            self.assertRaisesRegex(RuntimeError, "HTTP 404"),
        ):
            wait_for_chroma("fixture", 8001)
        self.assertEqual(run.call_count, 2)

    def test_redirect_is_not_ready(self) -> None:
        with (
            patch(
                "wait_for_chroma.subprocess.run",
                side_effect=[RUNNING, result(stdout="302")],
            ),
            self.assertRaisesRegex(RuntimeError, "HTTP 302"),
        ):
            wait_for_chroma("fixture", 8001)

    def test_terminated_container_prints_state_and_logs(self) -> None:
        with (
            patch("sys.argv", ["wait_for_chroma.py", "fixture"]),
            patch("wait_for_chroma.subprocess.run", side_effect=[EXITED, EXITED, result()]) as run,
            patch("sys.stderr") as stderr,
        ):
            self.assertEqual(main(), 1)
        self.assertIn("ExitCode", str(stderr.write.call_args_list))
        self.assertEqual(
            run.call_args_list[-1].args[0],
            ["docker", "logs", "--tail", "80", "fixture"],
        )

    def test_deadline_expires_after_persistent_reset(self) -> None:
        with (
            patch(
                "wait_for_chroma.subprocess.run",
                side_effect=[RUNNING, result(56, "000")],
            ) as run,
            patch("wait_for_chroma.time.monotonic", side_effect=[0, 0, 0, 1, 2]),
            patch("wait_for_chroma.time.sleep"),
            self.assertRaisesRegex(RuntimeError, "timed out.*curl exit 56"),
        ):
            wait_for_chroma("fixture", 8001, timeout=2)
        self.assertEqual(run.call_count, 2)


if __name__ == "__main__":
    unittest.main()
