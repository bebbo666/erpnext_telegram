"""Restrict Python test processes to local DB/Redis. Not a general OS sandbox."""
import os
import socket
import ipaddress

if os.environ.get("TG_TEST_NETWORK_GUARD") == "1":
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_resolve = socket.getaddrinfo
    def allowed(host):
        if host is None or host == "localhost" or host == b"localhost":
            return True
        try:
            return ipaddress.ip_address(host.split("%")[0]).is_loopback
        except (ValueError, TypeError, AttributeError):
            return False
    def verify(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            if not isinstance(address, tuple) or not allowed(address[0]):
                raise PermissionError("Acceptance network guard: external connection blocked")
    def connect(sock, address):
        verify(sock, address)
        return original_connect(sock, address)
    def connect_ex(sock, address):
        verify(sock, address)
        return original_connect_ex(sock, address)
    def resolve(host, *args, **kwargs):
        if not allowed(host):
            raise PermissionError("Acceptance network guard: external DNS blocked")
        return original_resolve(host, *args, **kwargs)
    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.getaddrinfo = resolve
    os.environ["TG_TEST_GUARD_ACTIVE"] = "1"
