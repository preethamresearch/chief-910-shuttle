"""Make the terminal demo readable on a plain Windows console.

The dataset and the story both use typographic characters, and a default
cp1252 console refuses them outright.  Rather than print mojibake or crash
mid-demo, ask the stream what it can encode and fall back to ASCII.
"""

import sys

FALLBACK = {
    "─": "-", "·": "|", "✓": "OK", "…": "..", "✕": "x", "“": '"', "”": '"',
    "’": "'", "‘": "'", "—": "--", "→": "->", "₹": "Rs", "✗": "x",
}


def setup():
    """Prefer UTF-8 and bare newlines on stdout, whatever the console says.

    The newline matters when output is redirected: Windows text mode would
    otherwise turn every ``\\n`` into ``\\r\\n`` and the JSON Lines file
    written by ``> out.jsonl`` would differ from the one written by ``-o``.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
        except (AttributeError, ValueError, OSError):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError, OSError):
                pass
    return _probe()


def _probe():
    encoding = getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        "─·✓…✕“”’—".encode(encoding)
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def plain(text, rich=None):
    """Swap typographic characters for ASCII when the console cannot take them."""
    if rich is None:
        rich = _probe()
    if rich:
        return text
    for fancy, flat in FALLBACK.items():
        text = text.replace(fancy, flat)
    return text.encode("ascii", "replace").decode("ascii")
