"""Words that must never reach a post, a caption or a reply, because the account is anonymous.

They are stored encoded, so this public repo filters them without spelling them out. Add one by decoding a line,
appending |word and encoding it again. The mailbox that receives event tips lives in .env (TIPS_MAILBOX), never here.
"""
import base64
import os
import re


def _words(blob):
    return base64.b64decode(blob).decode("utf-8").split("|")


HARD = _words("cnlhbiBodW50fHdpbGxpYW0gaHVudHx3aWxsaWFtIHJ5YW4gaHVudHx3aWxsaWFtIHJ5YW58ZGlzdHJpY3RvZnJ5YW58d21odW50fHdodW50fHJ5YW5odW50fHJ5YW4gd2lsbGlhbSBodW50")
SOFT = _words("cnlhbnx3aWxsaWFtfGh1bnQ=")
OTHER_WORK = _words("bWFya2V0dmVlcHxrZW9uYXxtdiBnbWFpbHxuZWVkcyB3aWxsaWFtfHBlbmRpbmctd2lsbGlhbS1hY3Rpb25zfGh1bnQgJiBtYWNoaW5lfGh1bnRncm93dGg=")
SOFT_RE = re.compile(r"\b(" + "|".join(map(re.escape, SOFT)) + r")\b", re.I)


def tips_mailbox():
    """The address that event tips are forwarded to. Raises when .env doesn't have it, so a run never reads the wrong inbox."""
    box = os.environ.get("TIPS_MAILBOX", "").strip()
    env = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not box and os.path.exists(env):
        for line in open(env, encoding="utf-8", errors="replace"):
            if line.strip().startswith("TIPS_MAILBOX="):
                box = line.split("=", 1)[1].strip().strip("\"'")
    if not box:
        raise RuntimeError("TIPS_MAILBOX is missing from .env")
    return box
