"""`tasmota-dashboard`: opens the dashboard in the browser."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser(description="Local dashboard for Tasmota smart plugs.")
    ap.add_argument("--demo", action="store_true", help="four pretend plugs, no hardware needed; your own data is not touched")
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--lan", action="store_true",
                    help="let other devices on your network open the dashboard (there is no login)")
    args = ap.parse_args()
    env = dict(os.environ)
    with tempfile.TemporaryDirectory(prefix="tasmota-demo-") as tmp:
        if args.demo:
            env["TASMOTA_DASHBOARD_HOME"] = os.environ["TASMOTA_DASHBOARD_HOME"] = tmp
            from . import demo
            demo.setup()
        print(f"Dashboard: http://localhost:{args.port}   (stop with Ctrl+C)", flush=True)
        try:
            code = subprocess.call(
                [sys.executable, "-m", "streamlit", "run", str(Path(__file__).with_name("app.py")),
                 "--server.port", str(args.port), "--server.address", "0.0.0.0" if args.lan else "127.0.0.1",
                 "--browser.gatherUsageStats", "false", "--server.showEmailPrompt", "false",
                 "--client.toolbarMode", "minimal", "--logger.hideWelcomeMessage", "true"], env=env)
        except KeyboardInterrupt:
            code = 0
    sys.exit(code)


if __name__ == "__main__":
    main()
