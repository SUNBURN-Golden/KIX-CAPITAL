"""Shared local computation bounds; these are not financial limits."""

MAX_REQUEST_BYTES = 8192


def request_length(headers, maximum):
    """Require one bounded decimal length and no transfer coding on local POSTs."""
    lengths = headers.get_all('Content-Length', [])
    if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
            or headers.get_all('Transfer-Encoding')):
        raise ValueError('INVALID_LENGTH')
    digits = lengths[0]
    if len(digits) > len(str(maximum)):
        raise OverflowError('BODY_TOO_LARGE')
    length = int(digits)
    if not 0 < length <= maximum:
        raise OverflowError('BODY_TOO_LARGE')
    return length
