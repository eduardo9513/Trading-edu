import subprocess
import time
import datetime
import sys
import os
import traceback
from zoneinfo import ZoneInfo

from risk.global_risk_manager import GlobalRiskManager

PROJECT_PATH = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(PROJECT_PATH, "system.log")

NY = ZoneInfo("America/New_York")

CHECK_INTERVAL = 10
RESTART_DELAY = 15


def log(msg):
    ts = datetime.datetime.now(NY).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def is_market_open():
    now = datetime.datetime.now(NY)

    open_time = now.replace(hour=9, minute=30, second=0, microsecond=0)
    close_time = now.replace(hour=16, minute=0, second=0, microsecond=0)

    return open_time <= now <= close_time


def start_bot():
    log("🚀 START BOT")

    return subprocess.Popen(
        [sys.executable, "-m", "app.main"],
        cwd=PROJECT_PATH
    )


def stop_bot(p):
    log("🛑 STOP BOT")

    p.terminate()
    try:
        p.wait(timeout=10)
    except:
        p.kill()


def main():
    log("🏦 SYSTEM ONLINE")

    process = None
    risk_manager = GlobalRiskManager()

    while True:
        try:
            market = is_market_open()
            can_trade, reason = risk_manager.can_trade()

            if market and can_trade:

                if process is None:
                    process = start_bot()

                elif process.poll() is not None:
                    log("💀 BOT CRASHED → RESTART")
                    time.sleep(RESTART_DELAY)
                    process = start_bot()

            else:
                if process and process.poll() is None:
                    stop_bot(process)
                    process = None

                if not market:
                    log("⏸️ MARKET CLOSED")
                else:
                    log(f"🛑 TRADING BLOCKED: {reason}")

            time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            log("⛔ MANUAL STOP")
            if process:
                stop_bot(process)
            break

        except Exception as e:
            log(f"🔥 CRITICAL ERROR: {e}")
            log(traceback.format_exc())
            time.sleep(5)


if __name__ == "__main__":
    main()