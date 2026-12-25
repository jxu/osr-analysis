"""Read the score metadata following the compressed osu! replay actions."""
import json
import lzma

from slider.utils import consume_int, consume_long, consume_string


def score_metadata(data, version):
    buf = bytearray(data[5:])  # mode and version
    for _ in range(3):
        consume_string(buf)
    del buf[:23]  # judgement counts, score, combo, perfect flag and mods
    consume_string(buf)  # life bar
    del buf[:8]  # timestamp
    size = consume_int(buf)
    del buf[:size]
    legacy = consume_long(buf)
    extra = {}
    if version >= 30000001:
        size = consume_int(buf)
        if not size or len(buf) < size:
            raise ValueError("Missing lazer score metadata")
        extra = json.loads(lzma.decompress(buf[:size]))
    return legacy, extra
