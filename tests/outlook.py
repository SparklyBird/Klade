"""Writes small .msg files like Outlook does: a compound file with one stream for every property. Only for the tests."""
import datetime
import math
import struct
from pathlib import Path

FREE, END, FAT, NONE = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF


def compound(tree: dict) -> bytes:
    """tree: {name: bytes or {name: ...}}. All streams are small, so they lie in the mini stream."""
    entries, mini, minifat = [["Root Entry", 5, NONE, NONE, NONE, END, 0]], b"", []

    def add(level: dict) -> int:
        """Adds the children of a storage as a balanced tree. The number of its root comes back."""
        made = []
        for name, value in sorted(level.items(), key=lambda x: (len(x[0]), x[0].upper())):
            i = len(entries)
            entries.append([name, 1 if isinstance(value, dict) else 2, NONE, NONE, NONE, 0 if isinstance(value, dict) else END, 0])
            if isinstance(value, dict):
                entries[i][4] = add(value)
            elif value:
                nonlocal mini
                count = math.ceil(len(value) / 64)
                first = len(minifat)
                minifat.extend([*range(first + 1, first + count), END])
                entries[i][5], entries[i][6] = first, len(value)
                mini += value + bytes(count * 64 - len(value))
            made.append(i)

        def branch(a, b) -> int:
            if a >= b:
                return NONE
            m = (a + b) // 2
            entries[made[m]][2], entries[made[m]][3] = branch(a, m), branch(m + 1, b)
            return made[m]
        return branch(0, len(made))
    entries[0][4] = add(tree)
    table = b""
    pad = lambda data: data + bytes(-len(data) % 512)
    parts = {"mini": pad(mini), "minifat": b"".join(struct.pack("<I", x) for x in minifat)}
    parts["minifat"] += b"\xff" * (-len(parts["minifat"]) % 512)
    count = {k: len(v) // 512 for k, v in parts.items()}
    count["dir"] = math.ceil(len(entries) * 128 / 512)
    sectors = 1 + sum(count.values())
    assert sectors <= 128, "too big for this small writer"
    start = {"dir": 1, "minifat": 1 + count["dir"], "mini": 1 + count["dir"] + count["minifat"]}
    fat = [FAT] + [FREE] * 127
    for k in ("dir", "minifat", "mini"):
        for i in range(count[k]):
            fat[start[k] + i] = start[k] + i + 1 if i + 1 < count[k] else END
    entries[0][5], entries[0][6] = start["mini"] if mini else END, len(mini)
    for name, kind, left, right, child, first, size in entries:
        raw = name.encode("utf-16-le") + b"\0\0"
        table += raw + bytes(64 - len(raw)) + struct.pack("<HBBIII", len(raw), kind, 1, left, right, child) + bytes(36) + struct.pack("<IQ", first, size)
    empty = b"".join((bytes(66), struct.pack("<BBIII", 0, 1, NONE, NONE, NONE), bytes(48)))
    table += empty[:128] * (-len(entries) % 4)
    head = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(16) + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + bytes(6) + struct.pack("<IIIIIIIII", 0, 1, start["dir"], 0, 4096, start["minifat"] if minifat else END, count["minifat"], END, 0)
    head += struct.pack("<I", 0) + b"\xff\xff\xff\xff" * 108
    return head + b"".join(struct.pack("<I", x) for x in fat) + table + parts["minifat"] + parts["mini"]


def msg(path: Path, subject: str, body: str, sender: str, address: str, when: datetime.datetime, files: dict | None = None):
    text = lambda x: x.encode("utf-16-le")
    ticks = int((when - datetime.datetime(1601, 1, 1)).total_seconds()) * 10 ** 7
    tree = {"__properties_version1.0": bytes(32) + struct.pack("<IIQ", 0x00390040, 6, ticks), "__substg1.0_0037001F": text(subject), "__substg1.0_1000001F": text(body), "__substg1.0_0C1A001F": text(sender), "__substg1.0_5D01001F": text(address), "__substg1.0_1035001F": text("<one@example.com>")}
    for i, (name, data) in enumerate((files or {}).items()):
        tree[f"__attach_version1.0_#{i:08X}"] = {"__substg1.0_3707001F": text(name), "__substg1.0_37010102": data}
    path.write_bytes(compound(tree))
