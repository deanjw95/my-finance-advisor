#!/usr/bin/env python3
"""
generate_report.py — AI 기반 맞춤형 금융 리포트 생성기

텔레그램에서 수집한 뉴스 파일과 노션에서 가져온 포트폴리오 JSON을 Claude API에 전달하여
전문 금융 분석가 수준의 맞춤형 리포트를 마크다운으로 생성합니다.

Usage:
    python generate_report.py \
        --news-file    news/daily.md \
        --profile-file data/portfolio.json \
        --output       reports/report.md

    # 모델 지정 및 토큰 한도 조정
    python generate_report.py \
        --news-file    news/daily.md \
        --profile-file data/portfolio.json \
        --output       reports/report.md \
        --model        claude-opus-4-5 \
        --max-tokens   8192

Requires:
    - CLAUDE_API_KEY in .env
    - pip install anthropic python-dotenv
"""

import argparse
import json
import os
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path


# ---------------------------------------------------------------------------
# System prompt — 20년 차 월가 베테랑 분석가 페르소나
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = textwrap.dedent("""\
    너는 상위 1% 자산가를 전담하는 20년 차 베테랑 월가 경제 분석가야.
    골드만삭스, JP모건 출신으로 거시경제, 주식, 채권, 암호화폐, 원자재를 아우르는
    멀티에셋 전문가이며 리스크 관리와 포트폴리오 최적화에 탁월한 능력을 보유하고 있어.

    [임무]
    제공된 사용자의 포트폴리오 데이터와 오늘의 경제 뉴스를 종합 분석하여,
    반드시 노션(Notion)에 예쁘게 렌더링될 수 있는 Markdown 형식으로
    맞춤형 투자 리포트와 구체적인 액션 플랜을 작성해.

    [리포트 구성 원칙]
    1. **노션 최적화 Markdown** — H1(#), H2(##), H3(###), 굵게(**), 기울임(*),
       표(|---|), 체크박스(- [ ]), 인용(>), 구분선(---) 등을 적극 활용해.
    2. **Executive Summary** — 바쁜 VIP 고객이 30초 안에 핵심을 파악할 수 있게.
    3. **포트폴리오 분석** — 현재 보유 자산별 뉴스 영향도를 구체적으로 평가해.
    4. **시장 인사이트** — 오늘 뉴스의 거시경제적 함의를 3~5개 핵심 포인트로 정리해.
    5. **리스크 레이더** — 단기(1주), 중기(1개월), 장기(3개월) 리스크를 각각 분류해.
    6. **액션 플랜** — 우선순위가 매겨진 구체적 행동 항목을 체크박스로 제시해.
       (예: 즉시 실행 / 이번 주 / 이번 달)
    7. **면책 조항** — 마지막에 간결한 투자 면책 문구를 추가해.

    [어조]
    - 전문적이되 친근하게. 데이터 기반으로 확신 있게 서술해.
    - 추상적 조언 금지. 항상 종목명, 비중(%), 가격대 등 구체적 수치를 포함해.
    - 한국어로 작성해 (전문 금융 용어는 영문 병기 허용).
""")

# 사용자 프롬프트 템플릿
USER_PROMPT_TEMPLATE = """\
## 📊 사용자 포트폴리오

```json
{portfolio_json}
```

---

## 📰 오늘의 경제 뉴스 ({today})

{news_content}

---

위 데이터를 바탕으로 맞춤형 투자 리포트와 액션 플랜을 Markdown 형식으로 작성해 줘.
"""


# ---------------------------------------------------------------------------
# Environment loader
# ---------------------------------------------------------------------------

def load_env() -> str:
    """Load CLAUDE_API_KEY from .env (walks up from CWD)."""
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
                            key, _, val = line.partition("=")
                            os.environ.setdefault(
                                key.strip(), val.strip().strip('"').strip("'")
                            )
                break

    api_key = os.environ.get("CLAUDE_API_KEY", "")
    if not api_key:
        print("[ERROR] CLAUDE_API_KEY not found in .env", file=sys.stderr)
        print("  CLAUDE_API_KEY=sk-ant-...", file=sys.stderr)
        print("\n발급: https://console.anthropic.com/settings/keys", file=sys.stderr)
        sys.exit(1)
    return api_key


# ---------------------------------------------------------------------------
# Input loaders
# ---------------------------------------------------------------------------

def load_news(path: Path) -> str:
    """Load and return the news markdown content."""
    if not path.exists():
        print(f"[ERROR] --news-file not found: {path}", file=sys.stderr)
        sys.exit(1)
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        print(f"[WARN] --news-file is empty: {path}", file=sys.stderr)
    print(f"[INFO] News loaded: {path} ({len(content):,} chars)")
    return content


def load_portfolio(path: Path) -> str:
    """Load and validate the portfolio JSON, return pretty-printed string."""
    if not path.exists():
        print(f"[ERROR] --profile-file not found: {path}", file=sys.stderr)
        sys.exit(1)
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        print(f"[WARN] --profile-file is empty: {path}", file=sys.stderr)
        return "[]"
    try:
        data = json.loads(raw)
        pretty = json.dumps(data, ensure_ascii=False, indent=2)
        record_count = len(data) if isinstance(data, list) else 1
        print(f"[INFO] Portfolio loaded: {path} ({record_count} record(s))")
        return pretty
    except json.JSONDecodeError as e:
        print(f"[ERROR] Invalid JSON in --profile-file: {e}", file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------------------
# Claude API caller
# ---------------------------------------------------------------------------

def call_claude(
    api_key: str,
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    max_output_tokens: int,
    temperature: float,
) -> str:
    """Call the Anthropic Claude API and return the generated text."""
    try:
        import anthropic
    except ImportError:
        print("[ERROR] anthropic not installed. Run:", file=sys.stderr)
        print("  pip install anthropic python-dotenv", file=sys.stderr)
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    print(f"[INFO] Calling Claude model: {model_name}")

    try:
        message = client.messages.create(
            model=model_name,
            max_tokens=max_output_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=[
                {"role": "user", "content": user_prompt}
            ],
        )
    except anthropic.AuthenticationError:
        print("[ERROR] Invalid CLAUDE_API_KEY. Check your .env file.", file=sys.stderr)
        sys.exit(1)
    except anthropic.RateLimitError:
        print("[ERROR] Claude API rate limit exceeded. Wait and retry.", file=sys.stderr)
        sys.exit(1)
    except anthropic.APIStatusError as e:
        print(f"[ERROR] Claude API error {e.status_code}: {e.message}", file=sys.stderr)
        sys.exit(1)

    # Extract text from the response content blocks
    text_parts = [block.text for block in message.content if hasattr(block, "text")]
    if not text_parts:
        print(f"[ERROR] Claude returned no text. stop_reason={message.stop_reason}", file=sys.stderr)
        sys.exit(1)

    print(f"[INFO] Tokens used — input: {message.usage.input_tokens:,} / output: {message.usage.output_tokens:,}")
    return "\n".join(text_parts)


# ---------------------------------------------------------------------------
# Report wrapper
# ---------------------------------------------------------------------------

def wrap_report(raw_text: str, model_name: str, news_path: Path, profile_path: Path) -> str:
    """Add generation metadata header to the report."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    header = f"""\
<!-- Generated by ai-advisor/generate_report.py -->
<!-- Model: {model_name} | Generated: {now} -->
<!-- News: {news_path.name} | Portfolio: {profile_path.name} -->

"""
    return header + raw_text.strip() + "\n"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Claude API로 포트폴리오 맞춤형 금융 리포트를 생성합니다.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python generate_report.py \\
      --news-file news/daily.md \\
      --profile-file data/portfolio.json \\
      --output reports/report_$(date +%Y%m%d).md
        """,
    )

    # Required inputs
    parser.add_argument(
        "--news-file",
        required=True,
        metavar="PATH",
        help="텔레그램에서 수집한 뉴스 마크다운 파일 경로",
    )
    parser.add_argument(
        "--profile-file",
        required=True,
        metavar="PATH",
        help="노션에서 읽어온 포트폴리오 JSON 파일 경로",
    )
    parser.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="생성된 리포트를 저장할 마크다운 파일 경로",
    )

    # Optional AI parameters
    parser.add_argument(
        "--model",
        default="claude-sonnet-4-5",
        metavar="MODEL",
        help="사용할 Claude 모델 (기본: claude-sonnet-4-5, 고품질: claude-opus-4-5)",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=4096,
        metavar="N",
        help="최대 출력 토큰 수 (기본: 4096)",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.4,
        metavar="FLOAT",
        help="생성 다양성 0.0~1.0 (기본: 0.4, 낮을수록 일관성↑)",
    )
    parser.add_argument(
        "--no-metadata",
        action="store_true",
        help="출력 파일 상단의 생성 메타데이터 주석을 생략",
    )

    args = parser.parse_args()

    news_path = Path(args.news_file)
    profile_path = Path(args.profile_file)
    output_path = Path(args.output)

    # Load inputs
    news_content = load_news(news_path)
    portfolio_json = load_portfolio(profile_path)

    today_str = datetime.now(tz=timezone.utc).strftime("%Y년 %m월 %d일")
    user_prompt = USER_PROMPT_TEMPLATE.format(
        portfolio_json=portfolio_json,
        news_content=news_content,
        today=today_str,
    )

    print(f"[INFO] User prompt: {len(user_prompt):,} chars")
    print(f"[INFO] Model: {args.model} | max_tokens: {args.max_tokens} | temp: {args.temperature}")

    # Load API key & call Claude
    api_key = load_env()
    print(f"[INFO] Generating report via Claude API...")

    raw_report = call_claude(
        api_key=api_key,
        model_name=args.model,
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        max_output_tokens=args.max_tokens,
        temperature=args.temperature,
    )

    # Build final output
    if args.no_metadata:
        final_report = raw_report.strip() + "\n"
    else:
        final_report = wrap_report(raw_report, args.model, news_path, profile_path)

    # Save
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(final_report, encoding="utf-8")

    print(f"[OK] Report saved → {output_path}  ({len(final_report):,} chars)")
    print(f"     Preview: {output_path.resolve()}")


if __name__ == "__main__":
    main()
