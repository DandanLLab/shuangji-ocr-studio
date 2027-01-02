#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shuangji OCR Studio unified launcher.

Modes:
  local (default)  Check environment, start backend + frontend host, open browser.
  server           Hide local model assets, bind 0.0.0.0, run backend for LAN/public use.
  docker           Hide local model assets, build and start the Docker Compose service.

Examples:
  python3 start.py
  python3 start.py --port 8787 --no-browser
  python3 start.py --check-env
  python3 start.py --server
  python3 start.py --server --public --foreground
  python3 start.py --server --install-service
  python3 start.py --docker
  python3 start.py --no-native        # disable in-process Rust native library
  python3 start.py --native-standalone  # run pure native Rust HTTP API server only

This is the only Python launcher for startup/deployment. OS wrappers start.sh /
start.bat only locate Python and delegate here; fallback static servers stay in
tools/serve_node.mjs and tools/serve_ps.ps1.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
SERVER_SCRIPT = ROOT / "backend" / "server.py"


def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def backend_cfg() -> dict:
    cfg = load_config()
    value = cfg.get("backend")
    return value if isinstance(value, dict) else {}


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket() as sock:
        return sock.connect_ex((host, port)) != 0


def health_ok(port: int, host: str = "127.0.0.1") -> bool:
    check_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    try:
        with urllib.request.urlopen(
            f"http://{check_host}:{port}/api/health", timeout=1
        ) as resp:
            return resp.status == 200
    except Exception:
        return False


def candidate_ports(preferred: int) -> list[int]:
    cfg = backend_cfg()
    ports: list[int] = [preferred]
    port_range = cfg.get("portRange")
    if isinstance(port_range, list) and len(port_range) >= 2:
        try:
            lo, hi = int(port_range[0]), int(port_range[1])
            if preferred < lo or preferred > hi:
                ports.extend(range(lo, hi + 1))
            else:
                ports.extend(range(preferred + 1, hi + 1))
                ports.extend(range(lo, preferred))
        except Exception:
            pass
    ports.extend(range(preferred + 1, preferred + 30))
    seen: set[int] = set()
    ordered: list[int] = []
    for port in ports:
        if port not in seen:
            seen.add(port)
            ordered.append(port)
    return ordered


def choose_port(preferred: int, host: str) -> tuple[int, bool]:
    """Return (port, already_running)."""
    for port in candidate_ports(preferred):
        if health_ok(port, host):
            return port, True
        if port_free(port, host):
            return port, False
    return preferred, False


def read_api_key() -> str:
    cfg = backend_cfg()
    auth = cfg.get("auth") or {}
    if not auth.get("enabled"):
        return ""
    configured = str(auth.get("apiKey") or "").strip()
    if configured:
        return configured
    runtime_file = ROOT / str(auth.get("runtimeFile") or "backend/runtime_auth.json")
    try:
        if runtime_file.is_file():
            return str(json.loads(runtime_file.read_text(encoding="utf-8")).get("apiKey") or "")
    except Exception:
        pass
    return ""


def build_url(port: int, include_key: bool = True) -> str:
    url = f"http://127.0.0.1:{port}/?backend=http://127.0.0.1:{port}"
    key = read_api_key() if include_key else ""
    if key:
        url += "&key=" + urllib.parse.quote(key, safe="")
    return url


def open_url(url: str, no_browser: bool) -> None:
    print(f"Frontend URL: {url}")
    if no_browser:
        return
    try:
        opened = webbrowser.open_new_tab(url)
        if opened:
            print("Browser opened automatically (backend URL and API key are filled in).")
        else:
            print("No desktop browser detected; open the URL above manually.")
    except Exception as exc:
        print(f"Failed to open browser automatically: {exc}. Open the URL above manually.")


def run_env_check(auto_install: bool) -> bool:
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from env_check import run as env_run

        return bool(env_run(auto_install=auto_install))
    except Exception as exc:
        print(f"Environment check skipped: {exc}")
        return True


def wait_health(port: int, host: str, proc: subprocess.Popen | None = None, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if health_ok(port, host):
            return True
        if proc is not None and proc.poll() is not None:
            return False
        time.sleep(0.25)
    return health_ok(port, host)


def hide_local_model() -> None:
    cfg = load_config()
    frontend = cfg.setdefault("frontend", {})
    if not isinstance(frontend, dict):
        frontend = {}
        cfg["frontend"] = frontend
    model_load = frontend.setdefault("modelLoad", {})
    if not isinstance(model_load, dict):
        model_load = {}
        frontend["modelLoad"] = model_load
    model_load["hideLocalModel"] = True
    save_config(cfg)
    print("Server deployment: hideLocalModel=true (local model assets are hidden from direct frontend download).")


def disable_auth() -> None:
    cfg = load_config()
    auth = cfg.setdefault("backend", {}).setdefault("auth", {})
    auth["enabled"] = False
    save_config(cfg)
    print("WARNING: authentication disabled (--public). Anyone who can reach this host can call the API.")


def terminate_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def install_stop_handlers() -> None:
    """Translate SIGTERM/SIGINT into KeyboardInterrupt so child processes are cleaned up."""
    def _stop(_signum, _frame):
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, _stop)
        except Exception:
            pass


def prepare_native_backend(args: argparse.Namespace, verbose: bool = True) -> dict:
    """启动前自动检查/构建原生后端库，并设置环境变量让现有 Python 后端自动联动原生库。"""
    if getattr(args, "no_native", False):
        os.environ["SHUANGJI_NATIVE_BACKEND"] = "0"
        if verbose:
            print("Native backend library: disabled by --no-native (Python backend only).")
        return {"ok": False, "disabled": True}
    provider = getattr(args, "native_provider", None)
    plugin = getattr(args, "native_plugin", None)
    if provider:
        os.environ["SHUANGJI_ACCEL_PROVIDER"] = provider
    if plugin:
        os.environ["SHUANGJI_ACCEL_LIB"] = plugin
    try:
        tools_dir = str(ROOT / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import native_setup
        res = native_setup.ensure_native_built(
            root=ROOT,
            auto_install_rust=False,
            jobs=2 if (os.cpu_count() or 2) <= 2 else None,
            verbose=verbose,
        )
        if res.get("ok"):
            os.environ["SHUANGJI_NATIVE_BACKEND"] = "1"
            if verbose:
                print(f"Native backend library: ready ({res.get('lib')})")
                print(f"Native backend binary : {res.get('binary')}")
                print("Native acceleration: enabled in-process; existing backend routes will connect automatically.")
        else:
            if verbose:
                print("Native backend library: unavailable — " + str(res.get("error") or "not built"))
                print("Hint: run `python3 install.py` (auto-installs Rust prerequisites and builds the native library); falling back to Python backend.")
        return res
    except Exception as exc:
        if verbose:
            print(f"Native backend library check skipped: {exc}")
        return {"ok": False, "error": str(exc)}


def run_native_standalone(args: argparse.Namespace) -> int:
    """只启动纯原生 Rust HTTP API 服务（无 Python 业务层）。"""
    res = prepare_native_backend(args, verbose=True)
    binary = res.get("binary") or ""
    if not res.get("ok") or not binary or not pathlib.Path(binary).is_file():
        print("Cannot start native standalone server: native binary is unavailable. Run `python3 install.py` first.")
        return 1
    host = args.host or backend_cfg().get("host") or "127.0.0.1"
    if host in ("0.0.0.0", "::", ""):
        bind_host = host
    else:
        bind_host = host
    preferred = int(args.port or backend_cfg().get("port") or 8787)
    port, existing = choose_port(preferred, "127.0.0.1" if bind_host in ("0.0.0.0", "::") else bind_host)
    if existing:
        print(f"Detected a running backend on port {port}; opening the frontend.")
        open_url(build_url(port), args.no_browser)
        return 0
    if port != preferred:
        print(f"Port {preferred} is busy; using free port {port}.")
    cmd = [binary, "--host", bind_host, "--port", str(port), "--root", str(ROOT)]
    if getattr(args, "native_provider", None):
        cmd += ["--provider", args.native_provider]
    if getattr(args, "native_plugin", None):
        cmd += ["--plugin", args.native_plugin]
    print("Starting pure native Rust backend (API only; frontend HTML is served by Python launcher / static host).")
    proc = subprocess.Popen(cmd, cwd=str(ROOT))
    try:
        if not wait_health(port, bind_host, proc, timeout=25.0):
            rc = proc.poll()
            print(f"Native backend did not become healthy in time (exit code: {rc}).")
            return 1
        print(f"Native API ready: http://127.0.0.1:{port}/api/health")
        print(f"API routes: /api/health /api/state /api/model_file_predict /api/predict_multi /api/predict_batch /api/native_accel/* /api/providers")
        try:
            return proc.wait()
        except KeyboardInterrupt:
            print("\nStopping native backend...")
            return 0
    finally:
        terminate_process(proc)


def run_local(args: argparse.Namespace) -> int:
    install_stop_handlers()
    if args.check_env:
        return 0 if run_env_check(auto_install=False) else 1
    if not SERVER_SCRIPT.is_file():
        print(f"Cannot find {SERVER_SCRIPT}. Run this script from the project root.")
        return 1

    host = args.host or "127.0.0.1"
    preferred = int(args.port or backend_cfg().get("port") or 8787)
    port, existing = choose_port(preferred, host)
    if existing:
        print(f"Detected a running Shuangji backend on port {port}; opening the frontend.")
        open_url(build_url(port), args.no_browser)
        return 0
    if port != preferred:
        print(f"Port {preferred} is busy; using free port {port}.")

    if not args.skip_env_check:
        run_env_check(auto_install=True)

    if getattr(args, "native_standalone", False):
        args.host = host
        args.port = port
        return run_native_standalone(args)
    prepare_native_backend(args)

    print(f"Starting backend + frontend host: http://127.0.0.1:{port}/ (backend: http://{host}:{port})")
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT), "--host", host, "--port", str(port)],
        cwd=str(ROOT),
    )
    try:
        if not wait_health(port, host, proc, timeout=25.0):
            rc = proc.poll()
            print(f"Backend did not become healthy in time (exit code: {rc}).")
            return 1
        open_url(build_url(port), args.no_browser)
        try:
            return proc.wait()
        except KeyboardInterrupt:
            print("\nStopping backend...")
            return 0
    finally:
        terminate_process(proc)


def install_systemd_service(host: str, port: int) -> bool:
    systemctl = shutil.which("systemctl")
    if not systemctl or os.geteuid() != 0:
        print("systemd service install skipped: requires root and systemctl.")
        return False
    unit_path = pathlib.Path("/etc/systemd/system/shuangji.service")
    unit = (
        "[Unit]\n"
        "Description=Shuangji OCR Backend\n"
        "After=network.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={ROOT}\n"
        f"ExecStart={sys.executable} {SERVER_SCRIPT} --host {host} --port {port}\n"
        "Restart=always\n"
        "RestartSec=3\n\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n"
    )
    unit_path.write_text(unit, encoding="utf-8")
    subprocess.run([systemctl, "daemon-reload"], check=False)
    subprocess.run([systemctl, "enable", "shuangji"], check=False)
    subprocess.run([systemctl, "restart", "shuangji"], check=False)
    print("Installed and started systemd service 'shuangji' (enabled on boot).")
    print("Logs: journalctl -u shuangji -f")
    time.sleep(1.0)
    key = read_api_key()
    if key:
        print(f"API key: {key}")
    return True


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "<server-ip>"


def run_server(args: argparse.Namespace) -> int:
    install_stop_handlers()
    if not SERVER_SCRIPT.is_file():
        print(f"Cannot find {SERVER_SCRIPT}. Run this script from the project root.")
        return 1
    host = args.host or "0.0.0.0"
    port = int(args.port or backend_cfg().get("port") or 8787)
    if args.install_service and (not shutil.which("systemctl") or getattr(os, "geteuid", lambda: 1)() != 0):
        print("systemd service install skipped: requires root and systemctl.")
        return 1
    hide_local_model()
    if args.public:
        disable_auth()

    if args.install_service:
        return 0 if install_systemd_service(host, port) else 1

    if not args.skip_env_check:
        run_env_check(auto_install=False)

    prepare_native_backend(args)

    if health_ok(port, host):
        print(f"Backend is already running on port {port}.")
        key = read_api_key()
        if key:
            print(f"API key: {key}")
        print(f"Open: http://{local_ip()}:{port}/")
        return 0

    cmd = [sys.executable, str(SERVER_SCRIPT), "--host", host, "--port", str(port)]
    print(f"Starting Shuangji server on {host}:{port} (Ctrl+C to stop)...")
    if args.foreground:
        try:
            return subprocess.call(cmd, cwd=str(ROOT))
        except KeyboardInterrupt:
            return 0

    log_path = ROOT / "server.log"
    with log_path.open("ab") as log_file:
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=(os.name != "nt"),
        )
    (ROOT / "server.pid").write_text(str(proc.pid), encoding="utf-8")
    if not wait_health(port, host, proc, timeout=25.0):
        print(f"Backend failed to become healthy; see {log_path}.")
        terminate_process(proc)
        return 1
    ip = local_ip()
    key = read_api_key()
    print(f"Started in background: PID {proc.pid}, log {log_path}, stop with: kill {proc.pid}")
    print(f"Server URL: http://{ip}:{port}/")
    if key:
        print(f"API key: {key}")
    print(f"When connecting from the frontend, set backend URL to http://{ip}:{port} and use the API key above.")
    return 0


def run_docker(args: argparse.Namespace) -> int:
    docker = shutil.which("docker")
    if not docker:
        print("Docker was not found. Install Docker first: https://docs.docker.com/get-docker/")
        return 1
    compose_cmd: list[str] | None = None
    if subprocess.run([docker, "compose", "version"], capture_output=True).returncode == 0:
        compose_cmd = [docker, "compose"]
    else:
        compose_bin = shutil.which("docker-compose")
        if compose_bin:
            compose_cmd = [compose_bin]
    if not compose_cmd:
        print("Docker Compose is not available (install the docker compose plugin).")
        return 1
    hide_local_model()
    auth_runtime = ROOT / "backend" / "runtime_auth.json"
    auth_runtime.parent.mkdir(parents=True, exist_ok=True)
    auth_runtime.touch(exist_ok=True)
    rc = subprocess.run(compose_cmd + ["up", "-d", "--build"], cwd=str(ROOT)).returncode
    if rc != 0:
        print("docker compose up failed.")
        return rc
    time.sleep(2.0)
    logs = subprocess.run([docker, "logs", "shuangji-ocr"], capture_output=True, text=True)
    lines = (logs.stdout or "") + (logs.stderr or "")
    for line in lines.splitlines()[-12:]:
        print(line)
    print(f"Container started. Open: http://{local_ip()}:8787/")
    print("Logs: docker logs -f shuangji-ocr   Stop: docker compose down")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Shuangji OCR Studio unified launcher (local / server / docker)."
    )
    parser.add_argument("--port", type=int, default=None, help="Backend port (default: config.json backend.port)")
    parser.add_argument("--host", default=None, help="Bind host (default: 127.0.0.1 locally, 0.0.0.0 for --server)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser")
    parser.add_argument("--skip-env-check", action="store_true", help="Skip environment check")
    parser.add_argument("--check-env", action="store_true", help="Run environment check only and exit")
    parser.add_argument("--server", action="store_true", help="Server mode: hide local model assets, bind 0.0.0.0")
    parser.add_argument("--public", action="store_true", help="Server mode: disable API authentication (dangerous)")
    parser.add_argument("--foreground", action="store_true", help="Server mode: run backend in the foreground")
    parser.add_argument("--install-service", action="store_true", help="Server mode: install and start systemd service (root)")
    parser.add_argument("--docker", action="store_true", help="Docker mode: build and start docker compose service")
    parser.add_argument("--no-native", action="store_true", help="Disable in-process Rust native backend library (Python backend only)")
    parser.add_argument("--native-standalone", action="store_true", help="Run the pure native Rust HTTP API server only (no static frontend host)")
    parser.add_argument("--native-provider", default=None, help="Native provider: auto|cpu|gpu|npu (default auto)")
    parser.add_argument("--native-plugin", default=None, help="Path to a ShuangjiAccel native plugin (.so/.dylib/.dll)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_env:
        return 0 if run_env_check(auto_install=False) else 1
    if args.docker:
        return run_docker(args)
    if args.server:
        return run_server(args)
    return run_local(args)


if __name__ == "__main__":
    sys.exit(main())
