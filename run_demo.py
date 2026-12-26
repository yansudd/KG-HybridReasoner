"""One-click entry point for the local web demo."""
from __future__ import annotations

import argparse
import socket
import threading
import time
import webbrowser
from pathlib import Path

from kgreason.server import ROOT, create_server


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def choose_port(start: int) -> int:
    for port in range(start, start + 20):
        if port_is_free(port):
            return port
    raise RuntimeError("无法找到可用端口")


def main() -> None:
    parser = argparse.ArgumentParser(description="KG-HybridReasoner local demo")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    port = choose_port(args.port)
    if port != args.port:
        print(f"端口 {args.port} 已被占用，改用 {port}。")
    server = create_server(port=port, root=ROOT)
    url = f"http://127.0.0.1:{port}/"
    print("\n" + "=" * 60)
    print("KG-HybridReasoner 本地演示已启动")
    print(f"打开地址：{url}")
    print("按 Ctrl+C 停止服务。")
    print("=" * 60 + "\n")
    if not args.no_browser:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
