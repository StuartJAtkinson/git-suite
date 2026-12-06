"""Local preview server for a `game-<title>` repository (`http://localhost:8123`)."""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve site/ directory on localhost")
    parser.add_argument("--dir", default="site", help="Directory to serve")
    parser.add_argument("--port", type=int, default=8123, help="Port number (default 8123)")
    args = parser.parse_args()

    serve_dir = Path(args.dir).resolve()
    handler = partial(SimpleHTTPRequestHandler, directory=str(serve_dir))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"Serving {serve_dir} at http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
