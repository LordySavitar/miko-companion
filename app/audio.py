"""Texto para voz: limpeza e divisão em frases em streaming."""

from __future__ import annotations

import re

_EMOJI = re.compile(
    "[" "\U0001F300-\U0001FAFF" "\U00002700-\U000027BF" "\U0001F000-\U0001F0FF"
    "\U00002600-\U000026FF" "\U0000FE00-\U0000FE0F" "\U0001F1E6-\U0001F1FF" "]+"
)
_MD = re.compile(r"[*_`#>~]+")
_STAR_ACTION = re.compile(r"(?<!\*)\*(?!\*)[^*\n]{1,80}\*(?!\*)")
_PAREN_ACTION = re.compile(r"[\(\[][^\)\]]{0,60}[\)\]]")
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
_SPACES = re.compile(r"\s+")

_ABBREV = {"sr.", "sra.", "dr.", "dra.", "prof.", "ex.", "etc.", "vs.", "p.ex.", "num."}


def clean_for_speech(text: str) -> str:
    text = _STAR_ACTION.sub("", text)
    text = _MD.sub("", text)
    text = _PAREN_ACTION.sub("", text)
    text = _EMOJI.sub("", text)
    text = text.replace("—", ",").replace("–", ",").replace("...", "…")
    text = _SPACES.sub(" ", text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    parts = _SENTENCE_END.split(text.strip())
    out: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and part.lower() in _ABBREV:
            out[-1] += " " + part
            continue
        out.append(part)
    return out


class SentenceBuffer:
    """Recebe tokens do LLM e devolve frases completas."""

    def __init__(self, min_len: int = 12, max_len: int = 320) -> None:
        self.buffer = ""
        self.min_len = min_len
        self.max_len = max_len

    def feed(self, token: str) -> list[str]:
        self.buffer += token
        ready: list[str] = []

        while True:
            match = re.search(r"[.!?…](?=\s|$)[\"')\]]*", self.buffer)
            if not match:
                break
            end = match.end()
            sentence = self.buffer[:end].strip()
            self.buffer = self.buffer[end:].lstrip()
            if len(sentence) >= self.min_len or not self.buffer:
                ready.append(sentence)

        if len(self.buffer) > self.max_len:
            cut = self.buffer.rfind(" ", 0, self.max_len)
            cut = cut if cut > 0 else self.max_len
            ready.append(self.buffer[:cut].strip())
            self.buffer = self.buffer[cut:].lstrip()

        return [s for s in ready if s]

    def flush(self) -> str | None:
        rest = self.buffer.strip()
        self.buffer = ""
        return rest or None
