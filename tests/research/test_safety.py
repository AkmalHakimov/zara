"""
Tests for private-network URL blocking in api/services/research.py.

SSRF safety contract:
- Loopback (127.x, ::1) must be blocked
- RFC-1918 private ranges (10.x, 172.16-31.x, 192.168.x) must be blocked
- Link-local (169.254.x) must be blocked
- IPv6 ULA and link-local must be blocked
- Public HTTPS URLs must pass the check
- Non-HTTP schemes must be blocked
"""
from __future__ import annotations
import pytest
from api.services.research import check_url_safe, PrivateNetworkError


class TestPrivateNetworkBlocking:

    # ── Loopback ────────────────────────────────────────────────────────────

    def test_blocks_localhost(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://localhost/")

    def test_blocks_127_0_0_1(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://127.0.0.1/secret")

    def test_blocks_127_x_x_x(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://127.255.255.255/")

    def test_blocks_ipv6_loopback(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://[::1]/")

    # ── RFC-1918 private ranges ─────────────────────────────────────────────

    def test_blocks_10_x(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://10.0.0.1/internal")

    def test_blocks_10_255_255_255(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://10.255.255.255/")

    def test_blocks_172_16(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://172.16.0.1/")

    def test_blocks_172_31(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://172.31.255.255/")

    def test_allows_172_32(self):
        """172.32.x is NOT in the private range — should not raise for IP itself."""
        # We only test the IP classification; DNS resolution is not mocked here.
        import ipaddress
        addr = ipaddress.ip_address("172.32.0.1")
        from api.services.research import _PRIVATE_NETWORKS
        is_private = any(addr in net for net in _PRIVATE_NETWORKS)
        assert not is_private

    def test_blocks_192_168(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://192.168.1.100/admin")

    def test_blocks_192_168_0_0(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://192.168.0.0/")

    # ── Link-local ──────────────────────────────────────────────────────────

    def test_blocks_link_local_ipv4(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://169.254.1.1/metadata")

    def test_blocks_link_local_ipv6(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://[fe80::1]/")

    # ── IPv6 private ────────────────────────────────────────────────────────

    def test_blocks_ipv6_ula(self):
        with pytest.raises(PrivateNetworkError):
            check_url_safe("http://[fc00::1]/")

    # ── Non-HTTP schemes ────────────────────────────────────────────────────

    def test_blocks_file_scheme(self):
        with pytest.raises((PrivateNetworkError, ValueError)):
            check_url_safe("file:///etc/passwd")

    def test_blocks_ftp_scheme(self):
        with pytest.raises((PrivateNetworkError, ValueError)):
            check_url_safe("ftp://example.com/")

    # ── Public URLs ─────────────────────────────────────────────────────────

    def test_allows_public_https(self):
        """A real public HTTPS URL must not raise (DNS resolution is skipped here)."""
        # check_url_safe resolves the hostname; to avoid real DNS in tests we
        # patch socket.getaddrinfo to return a routable address.
        import ipaddress
        public_ip = "93.184.216.34"  # example.com

        from unittest.mock import patch
        import socket

        def fake_getaddrinfo(host, port, *a, **kw):
            return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (public_ip, port or 443))]

        with patch("socket.getaddrinfo", side_effect=fake_getaddrinfo):
            check_url_safe("https://example.com/path")  # must not raise

    def test_allows_another_public_ip(self):
        import ipaddress
        from api.services.research import _PRIVATE_NETWORKS
        addr = ipaddress.ip_address("8.8.8.8")
        is_private = any(addr in net for net in _PRIVATE_NETWORKS)
        assert not is_private
