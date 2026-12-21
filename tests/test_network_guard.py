import socket
import pytest
from conftest import NetworkForbidden


def test_guard_cannot_be_masked_by_domain_xfail():
    assert not issubclass(NetworkForbidden, AssertionError)
    with pytest.raises(NetworkForbidden):
        socket.create_connection(("example.invalid", 80))
    with socket.socket() as sock, pytest.raises(NetworkForbidden):
        sock.connect(("127.0.0.1", 80))
