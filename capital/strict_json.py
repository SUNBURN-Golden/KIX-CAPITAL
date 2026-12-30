import json
import math


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def _finite_float(literal):
    value = float(literal)
    if not math.isfinite(value):
        raise ValueError('non-finite JSON number')
    return value


def loads(raw):
    if raw.startswith(b'\xef\xbb\xbf') or b'\x00' in raw:
        raise ValueError('rejected encoding')
    return json.loads(
        raw.decode('utf-8'), object_pairs_hook=_strict_object,
        parse_float=_finite_float,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError()),
    )
