"""Look inside a GGUF model file on Hugging Face without downloading it.

The first few megabytes hold everything we need: the chat template, which is a small program that builds every prompt,
and a map of what comes after it. The map says where the last piece should end, so bytes that somebody added behind it
show up as well. Nothing is loaded or run here, it is plain arithmetic on bytes. The size of the model doesn't matter.
"""
import struct

STEP, MOST = 256 << 10, 96 << 20                           # bytes read at a time, and at the very most
MAX_TEXT = 1 << 20
NUMBERS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
TEXT, LIST = 8, 9
TEMPLATE = "tokenizer.chat_template"
# How many values one block holds, and how many bytes that takes, for each type of tensor.
BLOCKS = {0: (1, 4), 1: (1, 2), 2: (32, 18), 3: (32, 20), 6: (32, 22), 7: (32, 24), 8: (32, 34), 9: (32, 40), 10: (256, 84),
          11: (256, 110), 12: (256, 144), 13: (256, 176), 14: (256, 210), 15: (256, 292), 16: (256, 66), 17: (256, 74),
          18: (256, 98), 19: (256, 50), 20: (32, 18), 21: (256, 110), 22: (256, 82), 23: (256, 136), 24: (1, 1), 25: (1, 2),
          26: (1, 4), 27: (1, 8), 28: (1, 8), 29: (256, 56), 30: (1, 2), 34: (256, 54), 35: (256, 66), 39: (32, 17),
          40: (64, 36), 41: (128, 18)}


class Unreadable(Exception):
    """This isn't a model file we understand, and why."""


class Front:
    """The front of a file. `read(count)` hands over the next bytes, and we only ask for what we turn out to need."""

    def __init__(self, read, size):
        self.read, self.size, self.data, self.at = read, size, bytearray(), 0

    def reach(self, end):
        if end > self.size: raise Unreadable("it ends too early")
        while end > len(self.data):
            if end > MOST: raise Unreadable("its first part is too long")
            more = self.read(max(STEP, end - len(self.data)))
            if not more: raise Unreadable("it ends too early")
            self.data += more

    def skip(self, count):
        self.reach(self.at + count)
        self.at += count

    def number(self, kind):
        size = struct.calcsize("<" + kind)
        self.skip(size)
        return struct.unpack_from("<" + kind, self.data, self.at - size)[0]

    def text(self):
        length = self.number("Q")
        if length > MAX_TEXT: raise Unreadable("a text in it is too long")
        self.skip(length)
        return self.data[self.at - length:self.at].decode("utf8", "replace")

    def value(self, kind, keep):
        """One value. Long lists, such as the vocabulary, are stepped over."""
        if kind == TEXT: return self.text()
        if kind in NUMBERS: return self.number(NUMBERS[kind])
        if kind != LIST: raise Unreadable(f"it has a value of an unknown kind ({kind})")
        of, count = self.number("I"), self.number("Q")
        if of in NUMBERS: self.skip(struct.calcsize("<" + NUMBERS[of]) * count)
        elif of == TEXT and keep: return [self.text() for _ in range(min(count, 100))]
        elif of == TEXT:
            for _ in range(count): self.skip(self.number("Q"))
        else: raise Unreadable("it has a list inside a list")


def look(read, size):
    """The chat templates of a file, and any bytes that belong to nothing in it."""
    front = Front(read, size)
    if size < 24: raise Unreadable("it is not a GGUF file")
    front.reach(4)
    if front.data[:4] != b"GGUF": raise Unreadable("it is not a GGUF file")
    front.at = 4
    if front.number("I") not in (2, 3): raise Unreadable("its version is unknown")
    tensors, values = front.number("Q"), front.number("Q")

    templates, align = {}, 32
    for _ in range(values):
        name, kind = front.text(), front.number("I")
        value = front.value(kind, keep=False)
        if name == "general.alignment" and isinstance(value, int) and value: align = value
        if isinstance(value, str) and (name == TEMPLATE or name.startswith(TEMPLATE + ".")):
            templates[name[len(TEMPLATE):].lstrip(".") or "default"] = value

    spans = []
    for _ in range(tensors):
        name, dims = front.text(), front.number("I")
        if dims > 8: raise Unreadable("a tensor in it has too many dimensions")
        count = 1
        for _ in range(dims): count *= front.number("Q")
        kind, offset = front.number("I"), front.number("Q")
        if kind not in BLOCKS: raise Unreadable(f"it has a tensor of an unknown type ({kind})")
        per_block, block_bytes = BLOCKS[kind]
        spans.append((offset, offset + count // per_block * block_bytes, name))
    start = -(-front.at // align) * align
    return {"templates": templates, "hidden": hidden(spans, start, size, align), "read": len(front.data), "size": size}


def hidden(spans, start, size, align):
    """Stretches that belong to no tensor. A gap shorter than the alignment is ordinary padding."""
    found, spans = [], sorted(spans)
    for (_, end, name), following in zip(spans, [s[0] for s in spans[1:]] + [size - start]):
        if following - end >= align:
            found.append({"bytes": following - end, "where": "at the end of the file" if following == size - start else f"after {name[:60]}"})
    return found[:20]
