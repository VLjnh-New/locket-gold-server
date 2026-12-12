"""Unified launcher for Locket Gold Server (Web/DNS/4G/AI) and Telegram Bot."""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Khoi chay dong thoi Locket Gold Server (sever.py) va Telegram Bot (bot.py)."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--server-only", action="store_true", help="Chi chay server Web/DNS/DoH (sever.py)")
    mode.add_argument("--bot-only", action="store_true", help="Chi chay Telegram Bot (bot.py)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")), help="Cong HTTP (mac dinh 8080)")
    parser.add_argument("--host", default="", help="Ten mien hoac IP public cho SERVER_HOST & DOH_TARGET_IP")
    parser.add_argument("--no-restart", action="store_true", help="Khong tu khoi dong lai khi tien trinh con thoat loi")
    return parser.parse_args()


def _stream_output(name: str, pipe, stop_event: threading.Event) -> None:
    try:
        for raw_line in iter(pipe.readline, b""):
            if not raw_line:
                break
            text = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            print(f"[{name}] {text}", flush=True)
            if stop_event.is_set() and pipe.closed:
                break
    except Exception:
        pass
    finally:
        try:
            pipe.close()
        except Exception:
            pass


def _wait_for_port(host: str, port: int, timeout_sec: float, stop_event: threading.Event) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline and not stop_event.is_set():
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return True
        except OSError:
            stop_event.wait(0.3)
    return False


def _terminate_proc(name: str, proc: Optional[subprocess.Popen]) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        print(f"[LAUNCHER] Dang dung {name} (PID {proc.pid})...", flush=True)
        proc.terminate()
        try:
            proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
    except Exception:
        pass


def _spawn_service(name: str, script_name: str, env: Dict[str, str], stop_event: threading.Event) -> subprocess.Popen:
    script_path = os.path.join(BASE_DIR, script_name)
    proc = subprocess.Popen(
        [sys.executable, "-u", script_path],
        cwd=BASE_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    t = threading.Thread(target=_stream_output, args=(name, proc.stdout, stop_event), daemon=True)
    t.start()
    print(f"[LAUNCHER] Da khoi chay {name} ({script_name}, PID {proc.pid})", flush=True)
    return proc


def main() -> int:
    args = _parse_args()

    child_env = os.environ.copy()
    child_env["PYTHONIOENCODING"] = "utf-8"
    child_env["PYTHONUNBUFFERED"] = "1"
    child_env["PORT"] = str(args.port)
    child_env["SERVER_API_URL"] = f"http://127.0.0.1:{args.port}"
    if args.host:
        child_env["SERVER_HOST"] = args.host.strip()
        child_env["DOH_TARGET_IP"] = args.host.strip()

    run_server = not args.bot_only
    run_bot = not args.server_only

    stop_event = threading.Event()
    procs: Dict[str, subprocess.Popen] = {}
    crash_times: Dict[str, List[float]] = {"SERVER": [], "BOT": []}
    bot_disabled = False

    def _handle_sig(_signum, _frame):
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_sig)

    try:
        if run_server:
            procs["SERVER"] = _spawn_service("SERVER", "sever.py", child_env, stop_event)
            if run_bot:
                ready = _wait_for_port("127.0.0.1", args.port, timeout_sec=15.0, stop_event=stop_event)
                if not ready and not stop_event.is_set():
                    print(f"[LAUNCHER] Canh bao: cong {args.port} chua mo sau 15s, van khoi dong BOT...", flush=True)

        if run_bot and not stop_event.is_set():
            procs["BOT"] = _spawn_service("BOT", "bot.py", child_env, stop_event)

        while not stop_event.is_set():
            time.sleep(0.8)
            for name in list(procs.keys()):
                proc = procs.get(name)
                if proc is None:
                    continue
                rc = proc.poll()
                if rc is None:
                    continue

                print(f"[LAUNCHER] {name} da dung (ma thoat: {rc})", flush=True)
                if args.no_restart or rc == 0:
                    if name == "SERVER" or not run_server:
                        stop_event.set()
                        break
                    del procs[name]
                    continue

                now = time.monotonic()
                recent = [ts for ts in crash_times[name] if now - ts < 60.0]
                recent.append(now)
                crash_times[name] = recent

                # Do not take down Gold Server if Telegram Bot keeps failing (e.g. token conflict)
                if name == "BOT" and run_server and len(recent) >= 5:
                    if not bot_disabled:
                        bot_disabled = True
                        print(
                            "[LAUNCHER] BOT loi lien tuc 5 lan trong 60s (co the trung BOT_TOKEN). "
                            "Tam dung BOT, van giu SERVER Gold chay on dinh!",
                            flush=True,
                        )
                    del procs[name]
                    continue

                if name == "SERVER" and len(recent) >= 5:
                    print("[LAUNCHER] SERVER loi lien tuc 5 lan trong 60s. Dung launcher.", flush=True)
                    stop_event.set()
                    break

                stop_event.wait(3.0)
                if stop_event.is_set():
                    break
                script = "sever.py" if name == "SERVER" else "bot.py"
                procs[name] = _spawn_service(name, script, child_env, stop_event)
    finally:
        for name in ("BOT", "SERVER"):
            _terminate_proc(name, procs.get(name))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
