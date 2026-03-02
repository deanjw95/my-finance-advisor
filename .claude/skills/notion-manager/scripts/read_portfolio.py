#!/usr/bin/env python3
"""
read_portfolio.py — Notion 단일 페이지 포트폴리오 리더

일반 노션 '페이지(Page)' 안에 작성된 텍스트 블록과 일반 표(Simple Table) 블록을
읽어서 AI가 소비하기 좋은 JSON 형태로 저장합니다.

출력 형식:
    {
        "profile":   "<텍스트 블록을 이어붙인 문자열>",
        "portfolio": [
            {"종목": "AAPL", "수량": "10", "평균단가": "170"},
            ...
        ]
    }

Usage:
    # stdout으로 출력
    python read_portfolio.py --page-id <PAGE_ID>

    # 파일로 저장 (pretty-print)
    python read_portfolio.py --page-id <PAGE_ID> --output data/portfolio.json --pretty

Requires:
    - NOTION_TOKEN in .env
    - pip install notion-client python-dotenv
"""

import argparse
import json
import os
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# 환경변수 로더
# ---------------------------------------------------------------------------

def load_env() -> str:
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
                            os.environ.setdefault(
                                key.strip(), value.strip().strip('"').strip("'")
                            )
                break

    token = os.environ.get("NOTION_TOKEN")
    if not token:
        print("[ERROR] NOTION_TOKEN not found. Add it to your .env file:", file=sys.stderr)
        print("  NOTION_TOKEN=secret_xxxxxxxxxxxxxxxxxxxx", file=sys.stderr)
        sys.exit(1)
    return token


def get_notion_client(token: str):
    """Initialize and return the Notion client."""
    try:
        from notion_client import Client
    except ImportError:
        print("[ERROR] notion-client not installed. Run:", file=sys.stderr)
        print("  pip install notion-client python-dotenv", file=sys.stderr)
        sys.exit(1)
    return Client(auth=token)


# ---------------------------------------------------------------------------
# 노션 ID 정규화
# ---------------------------------------------------------------------------

def normalize_page_id(raw: str) -> str:
    """
    노션 URL 또는 32자 hex → UUID 형식(8-4-4-4-12)으로 정규화합니다.
    예) https://notion.so/My-Page-abc123def456... → abc123de-f456-...
    """
    # URL에서 ID 추출
    if "notion.so" in raw:
        raw = raw.rstrip("/").split("?")[0].split("#")[0]
        raw = raw.split("/")[-1]       # 마지막 path segment
        raw = raw.split("-")[-1]       # 제목-ID 형식에서 ID만 추출

    # 하이픈 제거 후 순수 hex만 남기기
    hex_id = raw.replace("-", "").strip()

    if len(hex_id) != 32:
        print(f"[ERROR] 유효하지 않은 페이지 ID: {raw!r} (32자 hex 필요)", file=sys.stderr)
        sys.exit(1)

    # UUID 형식으로 재조합
    return "-".join([
        hex_id[0:8],
        hex_id[8:12],
        hex_id[12:16],
        hex_id[16:20],
        hex_id[20:32],
    ])


# ---------------------------------------------------------------------------
# 블록 패치 (페이지네이션 처리)
# ---------------------------------------------------------------------------

def fetch_blocks(client, block_id: str) -> list[dict]:
    """block_id의 자식 블록 전체를 페이지네이션 처리하여 반환합니다."""
    blocks = []
    cursor = None
    while True:
        kwargs: dict = {"block_id": block_id}
        if cursor:
            kwargs["start_cursor"] = cursor
        response = client.blocks.children.list(**kwargs)
        blocks.extend(response.get("results", []))
        if not response.get("has_more"):
            break
        cursor = response.get("next_cursor")
    return blocks


# ---------------------------------------------------------------------------
# rich_text 배열 → plain text 변환
# ---------------------------------------------------------------------------

def rich_text_to_str(rich_text_arr: list) -> str:
    """Notion rich_text 배열에서 plain text만 추출하여 합칩니다."""
    return "".join(rt.get("plain_text", "") for rt in rich_text_arr)


# ---------------------------------------------------------------------------
# 텍스트 블록 → profile_text
# ---------------------------------------------------------------------------

# 지원하는 텍스트 블록 타입과 마크다운 접두사 매핑
TEXT_BLOCK_PREFIXES: dict[str, str] = {
    "heading_1":          "# ",
    "heading_2":          "## ",
    "heading_3":          "### ",
    "paragraph":          "",
    "bulleted_list_item": "• ",
    "numbered_list_item": "- ",
    "quote":              "> ",
    "callout":            "💡 ",
    "to_do":              "",   # 별도 처리
}


def block_to_text(block: dict) -> str | None:
    """
    단일 블록을 텍스트 줄로 변환합니다.
    텍스트 블록이 아닌 경우 None을 반환합니다.
    """
    btype = block.get("type", "")

    if btype == "divider":
        return "---"

    if btype == "to_do":
        checked = block.get("to_do", {}).get("checked", False)
        prefix = "[x] " if checked else "[ ] "
        text = rich_text_to_str(block.get("to_do", {}).get("rich_text", []))
        return f"{prefix}{text}" if text else None

    if btype not in TEXT_BLOCK_PREFIXES:
        return None  # table, image, embed 등은 여기서 무시

    prefix = TEXT_BLOCK_PREFIXES[btype]
    rich_text = block.get(btype, {}).get("rich_text", [])
    text = rich_text_to_str(rich_text)
    return f"{prefix}{text}" if (text or prefix.strip()) else None


def extract_profile_text(blocks: list[dict]) -> str:
    """
    블록 목록에서 텍스트 블록만 골라 하나의 문자열로 합칩니다.
    table 블록은 건너뜁니다.
    """
    lines = []
    for block in blocks:
        line = block_to_text(block)
        if line is not None:
            lines.append(line)
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# 표(table) 블록 → portfolio_data
# ---------------------------------------------------------------------------

def extract_table(client, table_block: dict) -> list[dict]:
    """
    table 블록의 하위 table_row 블록들을 읽어
    첫 번째 행을 헤더로 사용하는 딕셔너리 리스트를 반환합니다.

    예시 반환:
        [
            {"종목": "AAPL", "수량": "10", "평균단가": "170"},
            {"종목": "BTC",  "수량": "0.5","평균단가": "60000"},
        ]
    """
    table_id = table_block["id"]
    row_blocks = fetch_blocks(client, table_id)

    # table_row 블록만 필터링
    rows: list[list[str]] = []
    for rb in row_blocks:
        if rb.get("type") != "table_row":
            continue
        cells = rb.get("table_row", {}).get("cells", [])
        # 각 셀은 rich_text 배열
        rows.append([rich_text_to_str(cell) for cell in cells])

    if not rows:
        return []

    # 첫 번째 행 = 헤더
    header = rows[0]
    # 빈 헤더 셀은 col_0, col_1, ... 로 대체
    header = [h if h.strip() else f"col_{i}" for i, h in enumerate(header)]

    records = []
    for row in rows[1:]:
        record: dict[str, str] = {}
        for i, col_name in enumerate(header):
            record[col_name] = row[i] if i < len(row) else ""
        records.append(record)

    return records


def extract_all_tables(client, blocks: list[dict]) -> list[dict]:
    """
    블록 목록에서 table 블록을 모두 찾아 테이블 데이터를 합칩니다.
    테이블이 하나뿐이면 그 데이터, 여러 개면 모두 이어붙입니다.
    """
    all_rows: list[dict] = []
    table_count = 0

    for block in blocks:
        if block.get("type") == "table":
            table_count += 1
            rows = extract_table(client, block)
            print(f"[INFO] 표 {table_count}: {len(rows)}행 읽음")
            all_rows.extend(rows)

    if table_count == 0:
        print("[WARN] 페이지에서 표(table) 블록을 찾지 못했습니다.", file=sys.stderr)

    return all_rows


# ---------------------------------------------------------------------------
# 페이지 메타 추출
# ---------------------------------------------------------------------------

def get_page_title(client, page_id: str) -> str:
    """노션 페이지의 제목을 반환합니다."""
    try:
        page = client.pages.retrieve(page_id=page_id)
        props = page.get("properties", {})
        # title 타입 프로퍼티 탐색
        for prop in props.values():
            if prop.get("type") == "title":
                return rich_text_to_str(prop.get("title", []))
        return "(제목 없음)"
    except Exception:
        return "(제목 조회 실패)"


# ---------------------------------------------------------------------------
# 메인
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="노션 단일 페이지에서 텍스트(프로필)와 표(포트폴리오)를 읽어옵니다.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  # stdout 출력
  python read_portfolio.py --page-id abc123def456...

  # 파일 저장
  python read_portfolio.py --page-id abc123def456... --output data/portfolio.json --pretty

출력 JSON 형식:
  {
      "profile":   "# 홍길동\\n투자 성향: 공격형\\n...",
      "portfolio": [
          {"종목": "AAPL", "수량": "10", "평균단가": "170"},
          ...
      ]
  }
        """,
    )
    parser.add_argument(
        "--page-id",
        required=True,
        metavar="PAGE_ID",
        help="노션 페이지 ID (32자 hex 또는 전체 URL)",
    )
    parser.add_argument(
        "--output",
        default=None,
        metavar="PATH",
        help="저장할 JSON 파일 경로 (생략 시 stdout 출력)",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="JSON을 들여쓰기하여 출력",
    )
    args = parser.parse_args()

    page_id = normalize_page_id(args.page_id)

    token = load_env()
    client = get_notion_client(token)

    # 페이지 제목 확인
    title = get_page_title(client, page_id)
    print(f"[INFO] 페이지: '{title}' ({page_id})")

    # 자식 블록 전체 가져오기
    print("[INFO] 블록 로딩 중...")
    blocks = fetch_blocks(client, page_id)
    print(f"[INFO] 총 {len(blocks)}개 블록 로드됨")

    # ── 프로필 텍스트 추출 ──────────────────────────────────────────────────
    profile_text = extract_profile_text(blocks)
    print(f"[INFO] profile_text: {len(profile_text)}자")

    # ── 포트폴리오 표 추출 ──────────────────────────────────────────────────
    portfolio_data = extract_all_tables(client, blocks)
    print(f"[INFO] portfolio_data: {len(portfolio_data)}행")

    # ── 최종 JSON 조합 ──────────────────────────────────────────────────────
    result = {
        "profile":   profile_text,
        "portfolio": portfolio_data,
    }

    indent = 2 if args.pretty else None
    output_json = json.dumps(result, ensure_ascii=False, indent=indent)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output_json, encoding="utf-8")
        print(f"[OK] 저장 완료 → {output_path}")
    else:
        print(output_json)


if __name__ == "__main__":
    main()
