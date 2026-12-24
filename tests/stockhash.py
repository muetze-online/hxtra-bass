"""Stock code as a checksum. A test that pins what the stock firmware holds at an address names more than eight
bytes, or a listing of its instructions, by digest(), not by the bytes: the repository holds no Line 6 code."""
import hashlib


def digest(data):
    """The first 16 hex digits of the SHA-256 of bytes, or of a listing's lines joined by newlines."""
    if not isinstance(data, (bytes, bytearray)):
        data = "\n".join(data).encode()
    return hashlib.sha256(bytes(data)).hexdigest()[:16]
