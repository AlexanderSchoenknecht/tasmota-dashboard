"""Books the energy use of every known plug. Run it all the time, or every few minutes.

    tasmota-logger              one reading, then stop (for cron or a systemd timer)
    tasmota-logger --every 300  keep running, one reading every 300 seconds
"""
from __future__ import annotations

import argparse
import time

from . import energy


def main() -> None:
    ap = argparse.ArgumentParser(description="Book the energy use of every known plug.")
    ap.add_argument("--every", type=int, metavar="SECONDS", help="keep running with this pause between readings")
    args = ap.parse_args()
    if args.every is not None and args.every < 10:
        ap.error("--every must be at least 10 seconds")
    while True:
        for r in energy.log_all():
            print(f"{r['name']}: " + (f"{r['watts']} W, booked {r['booked']:.4f} kWh" if "booked" in r else "")
                  + (f" ({r['note']})" if r.get("note") else ""), flush=True)
        if args.every is None:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    main()
