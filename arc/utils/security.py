"""Security, URL validation, and prompt-injection sanitization utilities."""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse, urlunparse


class SecurityError(ValueError):
    """Raised when a URL or input fails security validation."""


_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}


def _is_private_or_reserved_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        return False


def validate_url(url: str, *, allow_private: bool = False) -> str:
    """Validate and normalize an HTTP/HTTPS URL. Blocks unsafe schemes and SSRF targets."""
    if not url or not isinstance(url, str):
        raise SecurityError("URL must be a non-empty string.")

    cleaned = url.strip()
    if len(cleaned) > 2048:
        raise SecurityError("URL exceeds maximum allowed length (2048 characters).")

    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise SecurityError(f"Unsupported URL scheme '{scheme}'. Only http and https are allowed.")

    if not parsed.netloc or not parsed.hostname:
        raise SecurityError("URL must contain a valid hostname.")

    hostname = parsed.hostname.lower()
    if not allow_private:
        if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(".local"):
            raise SecurityError(f"Access to internal hostname '{hostname}' is blocked.")
        if _is_private_or_reserved_ip(hostname):
            raise SecurityError(f"Access to private/reserved IP '{hostname}' is blocked.")
        # Best-effort DNS resolution check when network is available
        try:
            infos = socket.getaddrinfo(hostname, None)
            for info in infos:
                addr = info[4][0]
                if _is_private_or_reserved_ip(addr):
                    raise SecurityError(
                        f"Hostname '{hostname}' resolves to private/reserved IP '{addr}'."
                    )
        except socket.gaierror:
            # DNS may be unavailable in offline tests; allow validation to proceed
            pass

    # Normalize scheme and netloc casing, strip fragments
    normalized = urlunparse(
        (scheme, parsed.netloc.lower(), parsed.path or "/", parsed.params, parsed.query, "")
    )
    return normalized


def normalize_url(url: str) -> str:
    """Lightweight URL normalization for deduplication (strips trailing slash & fragment)."""
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (parsed.scheme.lower(), parsed.netloc.lower(), path, parsed.params, parsed.query, "")
    )


def sanitize_untrusted_text(text: str, max_chars: int = 12000) -> str:
    """Sanitize untrusted webpage/PDF text before passing to the LLM.

    - Truncates to max_chars.
    - Strips control characters except newlines/tabs.
    - Neutralizes common prompt-injection delimiters.
    """
    if not text:
        return ""
    # Remove non-printable control chars
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    # Neutralize role/system markers that could confuse small instruct models
    cleaned = re.sub(r"<\|?(system|assistant|user|im_start|im_end)\|?>", "[tag]", cleaned, flags=re.I)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "\n...[truncated]"
    return cleaned


def sanitize_filename(name: str, max_len: int = 80) -> str:
    """Convert arbitrary text into a safe filesystem filename."""
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", name.strip()).strip("._-")
    return (safe or "arc_output")[:max_len]
