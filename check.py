"""Run reproducible checks in a fresh local service and isolated Chromium contexts."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading

from server.local import DemoServer

ROOT = Path(__file__).resolve().parent


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--output", type=Path, default=ROOT / "test-results")
    args.add_argument("--fastapi", action="store_true", help="also check installed optional adapter")
    args.add_argument("--perf", action="store_true", help="add CDP 4G simulation; host performance matters")
    args.add_argument("--server-only", action="store_true", help="skip all browser tests")
    opt = args.parse_args()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", OTEL_SDK_DISABLED="true")
    exe = sys.executable

    def run(*argv):
        subprocess.run(list(map(str, argv)), check=True, cwd=ROOT, env=env, timeout=300)

    run(exe, "-I", "-B", "-S", "checks/build/verify.py")
    run(exe, "-I", "-B", "-S", "checks/build/test_controls.py")
    run(exe, "-I", "-B", "-S", "checks/build/smoke.py")
    if opt.fastapi:
        run(exe, "-B", "checks/build/verify.py", "--installed")
        run(exe, "-B", "checks/build/smoke.py", "--fastapi")
        run(exe, "-B", "-m", "unittest", "discover", "-s", "tests/server", "-p", "*.py")
    else:
        run(exe, "-B", "-S", "-m", "unittest", "discover", "-s", "tests/server", "-p", "test*.py")
    if opt.server_only:
        print("Server checks passed. Browser checks explicitly excluded.")
        return
    node = os.environ.get("NODE_BIN") or shutil.which("node")
    if not node:
        sys.exit("Node.js required. Install Node.js or set NODE_BIN. No browser tests were run.")
    run(node, "-e", "require('playwright')")
    opt.output.mkdir(parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(prefix="stopbell-", dir=opt.output.resolve()))
    with DemoServer(0) as http:
        env["BASE_URL"] = f"http://127.0.0.1:{http.server_port}"
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            run(node, "tests/e2e/run.cjs", "--output", dest, "--offline-shell")
            run(node, "tests/interaction/edges.cjs")
            if opt.perf:
                run(node, "tests/perf/cold.cjs", dest / "cold.json")
        finally:
            http.shutdown()
            worker.join(timeout=3)
    print(f"Passed. Evidence in {dest.name}.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"Check failed with exit code {error.returncode}.")
