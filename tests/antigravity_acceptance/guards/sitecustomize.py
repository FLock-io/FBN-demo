"""Python test subprocess guard, loaded from the isolated test-only PYTHONPATH."""
import os
import sys


def network_guard(port=None):
    """A child may connect only to its assigned mock. The runner hosts several local mocks."""
    def guard(event, args):
        if event in ("socket.connect", "socket.sendto"):
            address = args[-1]
            if (not isinstance(address, tuple) or address[0] != "127.0.0.1"
                    or (port is not None and address[1] != port)):
                raise AssertionError("Only the local test service is available")
        elif event == "socket.getaddrinfo" and args[0] not in (None, "127.0.0.1"):
            raise AssertionError("External name lookup disabled for tests")
    return guard


if __name__ == "sitecustomize":
    url = os.environ.get("FBN_BASE_URL", "")
    host, _, port = url.rpartition(":")
    allowed = int(port) if host == "http://127.0.0.1" and port.isdigit() else 0
    sys.addaudithook(network_guard(allowed))
