#!/usr/bin/env python3
"""
write_report.py — 노션 페이지 업로더

분석된 마크다운 텍스트를 노션 페이지로 변환하여 업로드합니다.
기존 페이지를 업데이트하거나, 지정한 부모(페이지 또는 DB) 아래에 새 페이지를 생성합니다.

Usage:
    # 새 페이지 생성 (부모 페이지 하위)
    python write_report.py --parent-id <PAGE_ID> --title "분석 리포트" --input report.md

    # 기존 페이지 업데이트 (내용 덮어쓰기)
    python write_report.py --page-id <PAGE_ID> --input report.md

    # DB에 새 항목으로 추가
    python write_report.py --parent-id <DB_ID> --parent-type database --title "리포트" --input report.md

Requires:
    - NOTION_TOKEN in .env
    - pip install notion-client python-dotenv
"""

import argparse
import os
import re
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Environment & client helpers
# ---------------------------------------------------------------------------

def load_env():
    """Load NOTION_TOKEN from .env (walks up from CWD)."""
    try:
        from dotenv import load_dotenv
        for directory in [Path.cwd(), *Path.cwd().parents]:
            env_path = directory / ".env"
            if env_path.exists():
                load_dotenv(env_path)
                break
    except ImportError:
        for directory in [Path.cwd(), *Path.cwd().parents]:
            env_path = directory / ".env"
            if env_path.exists():
                with open(env_path) as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            key, _, value = line.partition("=")
                            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
                break

    token = os.environ.get("NOTION_TOKEN")
    if not token:
        print("[ERROR] NOTION_TOKEN not found. Add it to your .env file:", file=sys.stderr)
        print("  NOTION_TOKEN=secret_xxxxxxxxxxxxxxxxxxxx", file=sys.stderr)
        sys.exit(1)
    return token


def get_notion_client(token: str):
    try:
        from notion_client import Client
    except ImportError:
        print("[ERROR] notion-client not installed. Run:", file=sys.stderr)
        print("  pip install notion-client python-dotenv", file=sys.stderr)
        sys.exit(1)
    return Client(auth=token)


# ---------------------------------------------------------------------------
# Markdown → Notion blocks converter
# ---------------------------------------------------------------------------

def _rich_text(text: str) -> list[dict]:
    """Convert a plain text string into a Notion rich_text array."""
    return [{"type": "text", "text": {"content": text}}]


def _rich_text_inline(text: str) -> list[dict]:
    """
    Convert inline markdown (bold, italic, inline code, links) to rich_text array.
    Handles: **bold**, *italic*, `code`, [label](url)
    """
    tokens = []
    # Pattern order matters: links first, then bold, italic, code
    pattern = re.compile(
        r"(\[([^\]]+)\]\(([^)]+)\))"   # [label](url)
        r"|(\*\*(.+?)\*\*)"            # **bold**
        r"|(\*(.+?)\*)"                # *italic*
        r"|(`([^`]+)`)"                # `code`
    )
    last = 0
    for m in pattern.finditer(text):
        # Plain text before match
        if m.start() > last:
            tokens.append({"type": "text", "text": {"content": text[last:m.start()]}})
        if m.group(1):  # link
            tokens.append({
                "type": "text",
                "text": {"content": m.group(2), "link": {"url": m.group(3)}},
            })
        elif m.group(4):  # bold
            tokens.append({
                "type": "text",
                "text": {"content": m.group(5)},
                "annotations": {"bold": True},
            })
        elif m.group(6):  # italic
            tokens.append({
                "type": "text",
                "text": {"content": m.group(7)},
                "annotations": {"italic": True},
            })
        elif m.group(8):  # inline code
            tokens.append({
                "type": "text",
                "text": {"content": m.group(9)},
                "annotations": {"code": True},
            })
        last = m.end()
    if last < len(text):
        tokens.append({"type": "text", "text": {"content": text[last:]}})
    return tokens or _rich_text(text)


def markdown_to_blocks(markdown: str) -> list[dict]:
    """
    Convert markdown text to a list of Notion block objects.

    Supported elements:
      - H1/H2/H3 headings
      - Unordered lists (-, *)
      - Ordered lists (1.)
      - Checkboxes (- [ ] / - [x])
      - Blockquotes (>)
      - Fenced code blocks (``` ```)
      - Dividers (---)
      - Paragraph text (with inline formatting)

    Notion block limit: 100 blocks per API call — split if needed.
    """
    blocks: list[dict] = []
    lines = markdown.splitlines()
    i = 0
    in_code_block = False
    code_lang = ""
    code_lines: list[str] = []

    while i < len(lines):
        line = lines[i]

        # --- Fenced code block ---
        if line.strip().startswith("```"):
            if not in_code_block:
                in_code_block = True
                code_lang = line.strip()[3:].strip() or "plain text"
                code_lines = []
            else:
                in_code_block = False
                blocks.append({
                    "object": "block",
                    "type": "code",
                    "code": {
                        "rich_text": _rich_text("\n".join(code_lines)),
                        "language": code_lang,
                    },
                })
            i += 1
            continue

        if in_code_block:
            code_lines.append(line)
            i += 1
            continue

        stripped = line.strip()

        # --- Divider ---
        if re.match(r"^-{3,}$|^\*{3,}$|^_{3,}$", stripped):
            blocks.append({"object": "block", "type": "divider", "divider": {}})
            i += 1
            continue

        # --- Headings ---
        h3 = re.match(r"^### (.+)", line)
        h2 = re.match(r"^## (.+)", line)
        h1 = re.match(r"^# (.+)", line)
        if h1:
            blocks.append({
                "object": "block",
                "type": "heading_1",
                "heading_1": {"rich_text": _rich_text_inline(h1.group(1))},
            })
            i += 1
            continue
        if h2:
            blocks.append({
                "object": "block",
                "type": "heading_2",
                "heading_2": {"rich_text": _rich_text_inline(h2.group(1))},
            })
            i += 1
            continue
        if h3:
            blocks.append({
                "object": "block",
                "type": "heading_3",
                "heading_3": {"rich_text": _rich_text_inline(h3.group(1))},
            })
            i += 1
            continue

        # --- Blockquote ---
        if stripped.startswith("> "):
            blocks.append({
                "object": "block",
                "type": "quote",
                "quote": {"rich_text": _rich_text_inline(stripped[2:])},
            })
            i += 1
            continue

        # --- Checkbox ---
        checkbox_match = re.match(r"^[-*]\s+\[(x| )\]\s+(.*)", stripped, re.IGNORECASE)
        if checkbox_match:
            checked = checkbox_match.group(1).lower() == "x"
            blocks.append({
                "object": "block",
                "type": "to_do",
                "to_do": {
                    "rich_text": _rich_text_inline(checkbox_match.group(2)),
                    "checked": checked,
                },
            })
            i += 1
            continue

        # --- Unordered list ---
        ul_match = re.match(r"^[-*+]\s+(.*)", stripped)
        if ul_match:
            blocks.append({
                "object": "block",
                "type": "bulleted_list_item",
                "bulleted_list_item": {"rich_text": _rich_text_inline(ul_match.group(1))},
            })
            i += 1
            continue

        # --- Ordered list ---
        ol_match = re.match(r"^\d+\.\s+(.*)", stripped)
        if ol_match:
            blocks.append({
                "object": "block",
                "type": "numbered_list_item",
                "numbered_list_item": {"rich_text": _rich_text_inline(ol_match.group(1))},
            })
            i += 1
            continue

        # --- Empty line → skip ---
        if not stripped:
            i += 1
            continue

        # --- Paragraph (default) ---
        blocks.append({
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": _rich_text_inline(stripped)},
        })
        i += 1

    return blocks


# ---------------------------------------------------------------------------
# Notion API operations
# ---------------------------------------------------------------------------

BLOCK_CHUNK_SIZE = 100  # Notion API limit per append call


def _chunk(lst: list, size: int):
    for i in range(0, len(lst), size):
        yield lst[i: i + size]


def create_page(client, parent_id: str, parent_type: str, title: str, blocks: list[dict]) -> str:
    """Create a new Notion page and populate it with blocks. Returns the new page URL."""
    if parent_type == "database":
        parent = {"database_id": parent_id}
        properties = {
            "리포트 제목": {"title": _rich_text(title)},
        }
    else:
        parent = {"page_id": parent_id}
        properties = {
            "title": {"title": _rich_text(title)},
        }

    # Create page with first chunk of blocks (Notion allows up to 100 on creation)
    first_chunk = blocks[:BLOCK_CHUNK_SIZE]
    remaining = blocks[BLOCK_CHUNK_SIZE:]

    response = client.pages.create(
        parent=parent,
        properties=properties,
        children=first_chunk,
    )
    page_id = response["id"]
    page_url = response.get("url", "")

    # Append remaining blocks in chunks
    for chunk in _chunk(remaining, BLOCK_CHUNK_SIZE):
        client.blocks.children.append(block_id=page_id, children=chunk)

    return page_url


def update_page(client, page_id: str, blocks: list[dict]) -> str:
    """Clear existing content and replace with new blocks. Returns the page URL."""
    # Fetch and delete existing children
    existing = client.blocks.children.list(block_id=page_id)
    for block in existing.get("results", []):
        client.blocks.delete(block_id=block["id"])

    # Append new blocks in chunks
    for chunk in _chunk(blocks, BLOCK_CHUNK_SIZE):
        client.blocks.children.append(block_id=page_id, children=chunk)

    page = client.pages.retrieve(page_id=page_id)
    return page.get("url", "")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Upload a markdown report to a Notion page."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--parent-id",
        help="Parent page or database ID — creates a NEW page here",
    )
    group.add_argument(
        "--page-id",
        help="Existing page ID — OVERWRITES content of this page",
    )
    parser.add_argument(
        "--parent-type",
        choices=["page", "database"],
        default="page",
        help="Parent type when using --parent-id (default: page)",
    )
    parser.add_argument(
        "--title",
        default="Report",
        help="Page title (used when creating a new page)",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to the markdown file to upload",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] Input file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    markdown_text = input_path.read_text(encoding="utf-8")
    blocks = markdown_to_blocks(markdown_text)
    print(f"[INFO] Converted markdown → {len(blocks)} Notion blocks")

    token = load_env()
    client = get_notion_client(token)

    if args.page_id:
        print(f"[INFO] Updating existing page: {args.page_id}")
        url = update_page(client, args.page_id, blocks)
        print(f"[OK] Page updated → {url}")
    else:
        print(f"[INFO] Creating new page under {args.parent_type}: {args.parent_id}")
        url = create_page(client, args.parent_id, args.parent_type, args.title, blocks)
        print(f"[OK] Page created → {url}")


if __name__ == "__main__":
    main()
