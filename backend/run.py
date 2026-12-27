"""Starts the Bulk Mail Messenger backend."""

import logging
import os
import sys
import threading

import uvicorn

from app.config import Config
from app.main import create_app
from app.utils.lock import AlreadyRunning


def stop_when_parent_exits(server: uvicorn.Server) -> None:
    """The launcher holds our stdin open. When it closes, for any reason, shut down cleanly."""

    def watch() -> None:
        while sys.stdin.buffer.read(1024):
            pass
        server.should_exit = True

    threading.Thread(target=watch, daemon=True).start()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Request lines can hold search text and addresses, so they stay out of the log.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    config = Config.from_env()
    try:
        app = create_app(config)
    except AlreadyRunning:
        print("Bulk Mail Messenger is already running. Close the other copy first.", file=sys.stderr)
        return 3

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=config.host,
            port=config.port,
            access_log=False,
            log_config=None,
            # Live progress streams never end by themselves.
            timeout_graceful_shutdown=2,
        )
    )
    if os.environ.get("BMM_WATCH_STDIN") == "1":
        stop_when_parent_exits(server)
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
