_SIGNATURES = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg"}
SIGNATURE_LENGTH = max(map(len, _SIGNATURES))


def image_suffix(data: bytes) -> str | None:
    """Tell from the first bytes whether this is a PNG or JPEG file."""
    return next((suffix for start, suffix in _SIGNATURES.items() if data.startswith(start)), None)
