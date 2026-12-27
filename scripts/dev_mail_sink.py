"""Local development mail sink — a tiny SMTP server that stores messages.

Purpose: exercise the REAL forgot/reset code path locally (the app believes
it sent an email; the message lands in ``dev_mailbox/`` as a standard .eml
file you can open). This is a development aid only — production delivery
uses SMTP or the Resend HTTP transport (see docs/EMAIL_SETUP.md).

Usage:
    python scripts/dev_mail_sink.py [port]          # default 127.0.0.1:1025
    app env: SMTP_HOST=127.0.0.1 SMTP_PORT=1025 SMTP_FROM=dev@aegisreview.local

Then use "Forgot password?" in the app and open the newest file in
``dev_mailbox/`` — it contains the branded HTML and the plain-text part.
"""

from __future__ import annotations

import asyncio
import pathlib
import sys
import time

OUT = pathlib.Path(__file__).resolve().parent.parent / "dev_mailbox"


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    def send(line: str) -> None:
        writer.write((line + "\r\n").encode())

    send("220 dev-mail-sink ready")
    await writer.drain()
    data_from = to = ""
    in_data = False
    chunks: list[str] = []
    try:
        while True:
            raw = await reader.readline()
            if not raw:
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            upper = line.upper()
            if in_data:
                if line == ".":
                    in_data = False
                    OUT.mkdir(exist_ok=True)
                    ts = time.strftime("%Y%m%d-%H%M%S")
                    path = OUT / f"{ts}.eml"
                    path.write_text("\n".join(chunks) + "\n", encoding="utf-8")
                    print(f"dev-mail-sink: stored {path.name} "
                          f"(from={data_from!r} to={to!r})", flush=True)
                    chunks.clear()
                    send("250 message stored")
                else:
                    chunks.append(line)
                continue
            if upper.startswith("EHLO") or upper.startswith("HELO"):
                send("250-dev-mail-sink")
                send("250 OK")
            elif upper.startswith("STARTTLS"):
                send("502 not implemented")   # client falls back to plain
            elif upper.startswith("MAIL FROM"):
                data_from = line.split(":", 1)[-1].strip()
                send("250 OK")
            elif upper.startswith("RCPT TO"):
                to = line.split(":", 1)[-1].strip()
                send("250 OK")
            elif upper.startswith("DATA"):
                in_data = True
                send("354 end with <CRLF>.<CRLF>")
            elif upper.startswith("QUIT"):
                send("221 bye")
                await writer.drain()
                return
            elif upper.startswith("RSET") or upper.startswith("NOOP"):
                send("250 OK")
            else:
                send("250 OK")
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


async def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 1025
    OUT.mkdir(exist_ok=True)
    server = await asyncio.start_server(handle, "127.0.0.1", port)
    print(f"dev-mail-sink listening on 127.0.0.1:{port} -> {OUT}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
