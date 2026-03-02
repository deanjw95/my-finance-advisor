#!/usr/bin/env python3
"""
fetch_daily_news.py — 텔레그램 채널 일일 뉴스 크롤러

지정한 텔레그램 채널에서 지난 24시간(또는 사용자 지정 시간) 동안의 메시지를
수집하여 하나의 .txt 또는 .md 파일로 저장합니다.

Usage:
    # 단일 채널 수집 → 마크다운 저장
    python fetch_daily_news.py --channels username1 --output news/daily.md

    # 여러 채널 수집 → 텍스트 저장
    python fetch_daily_news.py --channels ch1 ch2 ch3 --output news/daily.txt

    # 최근 48시간 수집
    python fetch_daily_news.py --channels username1 --hours 48 --output news/2day.md

    # 채널 목록 파일 사용
    python fetch_daily_news.py --channels-file channels.txt --output news/daily.md

Requires:
    - TELEGRAM_API_ID, TELEGRAM_API_HASH in .env
    - pip install telethon python-dotenv
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


# ---------------------------------------------------------------------------
# Environment loader
# ---------------------------------------------------------------------------

def load_env() -> tuple[int, str]:
    """Load TELEGRAM_API_ID and TELEGRAM_API_HASH from .env (walks up from CWD)."""
    try:
        from dotenv import load_dotenv
        for directory in [Path.cwd(), *Path.cwd().parents]:
            env_path = directory / ".env"
            if env_path.exists():
                load_dotenv(env_path)
                break
    except ImportError:
        # Fallback: manual .env parser
        for directory in [Path.cwd(), *Path.cwd().parents]:
            env_path = directory / ".env"
            if env_path.exists():
                with open(env_path) as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            key, _, val = line.partition("=")
                            os.environ.setdefault(
                                key.strip(), val.strip().strip('"').strip("'")
                            )
                break

    api_id_str = os.environ.get("TELEGRAM_API_ID", "")
    api_hash = os.environ.get("TELEGRAM_API_HASH", "")

    errors = []
    if not api_id_str:
        errors.append("TELEGRAM_API_ID")
    if not api_hash:
        errors.append("TELEGRAM_API_HASH")

    if errors:
        print("[ERROR] Missing credentials in .env:", file=sys.stderr)
        for e in errors:
            print(f"  {e}=<your_value>", file=sys.stderr)
        print("\n발급: https://my.telegram.org → API Development Tools", file=sys.stderr)
        sys.exit(1)

    try:
        api_id = int(api_id_str)
    except ValueError:
        print(f"[ERROR] TELEGRAM_API_ID must be an integer, got: {api_id_str!r}", file=sys.stderr)
        sys.exit(1)

    return api_id, api_hash


# ---------------------------------------------------------------------------
# Telethon helpers
# ---------------------------------------------------------------------------

def get_client(api_id: int, api_hash: str):
    """Create and return a TelegramClient."""
    try:
        from telethon import TelegramClient
    except ImportError:
        print("[ERROR] telethon not installed. Run:", file=sys.stderr)
        print("  pip install telethon python-dotenv", file=sys.stderr)
        sys.exit(1)

    # Session file stored alongside the script (gitignore it!)
    session_path = Path(__file__).parent / ".telegram_session"
    return TelegramClient(str(session_path), api_id, api_hash)


async def fetch_channel_messages(
    client,
    channel: str,
    since: datetime,
    min_length: int = 0,
) -> list[dict]:
    """
    Fetch messages from `channel` posted after `since`.

    Returns a list of dicts with keys:
        channel, message_id, date, sender_id, text, media_type, url
    """
    from telethon.tl.types import MessageMediaPhoto, MessageMediaDocument

    messages = []
    try:
        entity = await client.get_entity(channel)
        display_name = getattr(entity, "title", None) or getattr(entity, "username", channel)

        async for msg in client.iter_messages(entity, offset_date=None, reverse=False):
            # Stop once we go past our time window
            if msg.date < since:
                break

            text = msg.text or msg.message or ""
            if len(text) < min_length:
                continue

            # Detect media type
            media_type = None
            if msg.media:
                if isinstance(msg.media, MessageMediaPhoto):
                    media_type = "photo"
                elif isinstance(msg.media, MessageMediaDocument):
                    media_type = "document"
                else:
                    media_type = "other"

            # Build message URL (works for public channels)
            username = getattr(entity, "username", None)
            url = f"https://t.me/{username}/{msg.id}" if username else None

            messages.append({
                "channel": display_name,
                "channel_id": channel,
                "message_id": msg.id,
                "date": msg.date,
                "sender_id": msg.sender_id,
                "text": text.strip(),
                "media_type": media_type,
                "url": url,
            })

        print(f"[INFO] {display_name}: {len(messages)} message(s) fetched")

    except Exception as exc:
        print(f"[WARN] Could not fetch '{channel}': {exc}", file=sys.stderr)

    return messages


# ---------------------------------------------------------------------------
# Output formatters
# ---------------------------------------------------------------------------

def _fmt_date(dt: datetime) -> str:
    return dt.astimezone().strftime("%Y-%m-%d %H:%M %Z")


def build_markdown(all_messages: list[dict], since: datetime, until: datetime) -> str:
    """Render collected messages as a structured Markdown document."""
    lines = [
        "# 텔레그램 일일 뉴스 수집",
        "",
        f"**수집 기간**: {_fmt_date(since)} ~ {_fmt_date(until)}",
        f"**총 메시지**: {len(all_messages)}건",
        "",
        "---",
        "",
    ]

    # Group by channel
    channels: dict[str, list[dict]] = {}
    for msg in all_messages:
        channels.setdefault(msg["channel"], []).append(msg)

    for channel_name, msgs in channels.items():
        # Sort oldest → newest within channel
        msgs.sort(key=lambda m: m["date"])
        lines.append(f"## {channel_name}  ({len(msgs)}건)")
        lines.append("")

        for msg in msgs:
            date_str = _fmt_date(msg["date"])
            url_str = f" · [링크]({msg['url']})" if msg["url"] else ""
            media_str = f" · `[{msg['media_type']}]`" if msg["media_type"] else ""
            lines.append(f"### {date_str}{url_str}{media_str}")
            lines.append("")

            if msg["text"]:
                # Indent multi-line messages as a blockquote
                for line in msg["text"].splitlines():
                    lines.append(f"> {line}" if line else ">")
            else:
                lines.append("> *(텍스트 없음)*")

            lines.append("")

        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def build_text(all_messages: list[dict], since: datetime, until: datetime) -> str:
    """Render collected messages as plain text (AI-friendly)."""
    lines = [
        "=== 텔레그램 일일 뉴스 수집 ===",
        f"수집 기간: {_fmt_date(since)} ~ {_fmt_date(until)}",
        f"총 메시지: {len(all_messages)}건",
        "=" * 50,
        "",
    ]

    # Group by channel
    channels: dict[str, list[dict]] = {}
    for msg in all_messages:
        channels.setdefault(msg["channel"], []).append(msg)

    for channel_name, msgs in channels.items():
        msgs.sort(key=lambda m: m["date"])
        lines.append(f"[채널: {channel_name}] ({len(msgs)}건)")
        lines.append("-" * 40)

        for msg in msgs:
            date_str = _fmt_date(msg["date"])
            url_str = f" | {msg['url']}" if msg["url"] else ""
            media_str = f" | 미디어: {msg['media_type']}" if msg["media_type"] else ""
            lines.append(f"[{date_str}{url_str}{media_str}]")
            if msg["text"]:
                lines.append(msg["text"])
            else:
                lines.append("(텍스트 없음)")
            lines.append("")

        lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main async entrypoint
# ---------------------------------------------------------------------------

async def run(args):
    since = datetime.now(tz=timezone.utc) - timedelta(hours=args.hours)
    until = datetime.now(tz=timezone.utc)

    # Resolve channel list
    channels: list[str] = list(args.channels or [])
    if args.channels_file:
        ch_file = Path(args.channels_file)
        if not ch_file.exists():
            print(f"[ERROR] --channels-file not found: {ch_file}", file=sys.stderr)
            sys.exit(1)
        for line in ch_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                channels.append(line)

    if not channels:
        print("[ERROR] No channels specified. Use --channels or --channels-file.", file=sys.stderr)
        sys.exit(1)

    # Remove duplicates while preserving order
    seen: set[str] = set()
    unique_channels = []
    for ch in channels:
        if ch not in seen:
            seen.add(ch)
            unique_channels.append(ch)

    api_id, api_hash = load_env()
    client = get_client(api_id, api_hash)

    print(f"[INFO] Connecting to Telegram...")
    print(f"[INFO] Fetching last {args.hours}h from {len(unique_channels)} channel(s)...")

    all_messages: list[dict] = []
    async with client:
        for channel in unique_channels:
            msgs = await fetch_channel_messages(
                client,
                channel,
                since,
                min_length=args.min_length,
            )
            all_messages.extend(msgs)

    print(f"[INFO] Total collected: {len(all_messages)} messages")

    if not all_messages:
        print("[WARN] No messages collected. Check channel names and time window.")

    # Determine output format from extension
    output_path = Path(args.output)
    fmt = args.format
    if fmt == "auto":
        fmt = "md" if output_path.suffix.lower() == ".md" else "txt"

    if fmt == "md":
        content = build_markdown(all_messages, since, until)
    else:
        content = build_text(all_messages, since, until)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    print(f"[OK] Saved → {output_path}  ({len(content):,} chars, {len(all_messages)} messages)")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="텔레그램 채널에서 지난 N시간 메시지를 수집하여 파일로 저장합니다.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python fetch_daily_news.py --channels durov --output news/daily.md
  python fetch_daily_news.py --channels ch1 ch2 --hours 48 --output news/2day.txt
  python fetch_daily_news.py --channels-file my_channels.txt --output news/daily.md
        """,
    )

    ch_group = parser.add_mutually_exclusive_group()
    ch_group.add_argument(
        "--channels",
        nargs="+",
        metavar="CHANNEL",
        help="채널 username 또는 공개 링크 (공백으로 구분, 예: durov bloomberg_crypto)",
    )
    ch_group.add_argument(
        "--channels-file",
        metavar="FILE",
        help="채널 목록 파일 (한 줄에 하나, # 주석 허용)",
    )

    parser.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="출력 파일 경로 (확장자로 포맷 자동 감지: .md / .txt)",
    )
    parser.add_argument(
        "--hours",
        type=float,
        default=24.0,
        help="수집할 과거 시간 범위 (기본: 24)",
    )
    parser.add_argument(
        "--format",
        choices=["auto", "md", "txt"],
        default="auto",
        help="출력 포맷 (기본: 확장자 자동 감지)",
    )
    parser.add_argument(
        "--min-length",
        type=int,
        default=0,
        metavar="N",
        help="최소 텍스트 길이 (N자 미만 메시지 건너뜀, 기본: 0)",
    )

    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
