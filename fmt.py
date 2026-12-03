"""Pembersih & pemotong output Gemini supaya rapi di Discord."""
import re

_PREFIX = re.compile(r"^\s*(\[?sumi\]?|\*\*sumi\*\*)\s*[:：]\s*", re.I)
_H4 = re.compile(r"^#{4,}\s+(.*)")


def clean_output(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").strip()
    text = _PREFIX.sub("", text)
    # cegah ping massal
    text = text.replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere")

    out, in_code, in_table = [], False, False
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("```"):
            if in_table:
                out.append("```")
                in_table = False
            in_code = not in_code
            out.append(line.rstrip())
            continue
        if in_code:
            out.append(line.rstrip())
            continue
        is_row = s.startswith("|") and s.endswith("|") and s.count("|") >= 2
        if is_row and not in_table:       # Discord tidak render tabel -> bungkus code block
            out.append("```")
            in_table = True
        elif not is_row and in_table:
            out.append("```")
            in_table = False
        if in_table:
            out.append(line.rstrip())
            continue
        m = _H4.match(s)
        out.append(f"**{m.group(1)}**" if m else line.rstrip())
    if in_table or in_code:
        out.append("```")
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_message(text: str, limit: int = 1900):
    """Potong per baris; blok kode yang terpotong ditutup & dibuka lagi."""
    text = (text or "").strip()
    if not text:
        return []
    chunks, buf, has, fence = [], "", False, None
    width = limit - 20

    def flush():
        nonlocal buf, has
        if has:
            out = buf.rstrip("\n")
            if fence is not None:
                out += "\n```"
            chunks.append(out)
        buf = f"```{fence}\n" if fence is not None else ""
        has = False

    for line in text.split("\n"):
        pieces = [line[i:i + width] for i in range(0, len(line), width)] or [""]
        for piece in pieces:
            add = piece + "\n"
            if len(buf) + len(add) + 4 > limit:
                flush()
            buf += add
            has = True
            st = piece.strip()
            if st.startswith("```"):
                fence = None if fence is not None else st[3:].strip()
    if has:
        out = buf.rstrip("\n")
        if fence is not None:
            out += "\n```"
        chunks.append(out)
    return chunks
