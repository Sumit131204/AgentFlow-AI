"""Wait for the disposable CI Chroma container to serve its HTTP heartbeat."""

import argparse
import json
import os
import subprocess
import sys
import time


def wait_for_chroma(container: str, port: int, timeout: float = 60) -> None:
    endpoint = f"http://127.0.0.1:{port}/api/v2/heartbeat"
    deadline = time.monotonic() + timeout
    last_failure = "no response"
    while (remaining := deadline - time.monotonic()) > 0:
        state = subprocess.run(
            ["docker", "inspect", "--format", "{{json .State}}", container],
            capture_output=True,
            text=True,
            check=True,
            timeout=min(5, remaining),
        )
        status = json.loads(state.stdout)
        if not status["Running"]:
            raise RuntimeError(
                f"Chroma container terminated before readiness: {state.stdout.strip()}"
            )

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            probe = subprocess.run(
                [
                    "curl",
                    "--silent",
                    "--show-error",
                    "--fail",
                    "--noproxy",
                    "127.0.0.1",
                    "--max-time",
                    str(min(3, remaining)),
                    "--output",
                    os.devnull,
                    "--write-out",
                    "%{http_code}",
                    endpoint,
                ],
                capture_output=True,
                text=True,
                timeout=remaining,
            )
        except subprocess.TimeoutExpired:
            last_failure = "heartbeat request timed out"
            break
        if probe.returncode == 0 and probe.stdout == "200":
            print(f"Chroma ready: {endpoint} (HTTP 200)")
            return

        last_failure = f"curl exit {probe.returncode}, HTTP {probe.stdout}: {probe.stderr.strip()}"
        # Connection refused, timeout, empty reply, send/receive failure (including TCP reset).
        # Preserve curl's original retryable HTTP statuses and fail on permanent errors.
        if probe.returncode not in {7, 28, 52, 55, 56} and not (
            probe.returncode == 22
            and probe.stdout in {"408", "429", "500", "502", "503", "504", "522", "524"}
        ):
            raise RuntimeError(f"Chroma heartbeat failed: {last_failure}")
        print(f"Waiting for Chroma: {last_failure}", flush=True)
        time.sleep(max(0, min(2, deadline - time.monotonic())))

    raise RuntimeError(f"Chroma heartbeat timed out after {timeout:g}s: {last_failure}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    try:
        wait_for_chroma(args.container, args.port)
    except (RuntimeError, subprocess.SubprocessError, OSError) as error:
        print(f"Chroma readiness failed: {error}", file=sys.stderr, flush=True)
        for command in (
            ["docker", "inspect", "--format", "{{json .State}}", args.container],
            ["docker", "logs", "--tail", "80", args.container],
        ):
            try:
                subprocess.run(command, check=True, timeout=5)
            except (subprocess.SubprocessError, OSError) as diagnostic_error:
                print(f"Chroma diagnostic failed: {diagnostic_error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
