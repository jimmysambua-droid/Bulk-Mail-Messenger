"""Runs the pymap IMAP server, which otherwise needs Unix signal handlers to start."""

import asyncio
import socket
import sys

from pymap.main import main

asyncio.AbstractEventLoop.add_signal_handler = lambda *args: None
# Looking up this computer's own name can take seconds per connection.
socket.getfqdn = lambda *args: "localhost"

if __name__ == "__main__":
    sys.exit(main())
