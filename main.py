#!/usr/bin/env python3
"""
main.py — AI 금융 어드바이저 파이프라인 오케스트레이터

4단계 파이프라인을 순차 실행합니다:
  1단계 │ 노션 포트폴리오 다운로드  → data/portfolio.json
  2단계 │ 텔레그램 뉴스 수집        → news/daily.md
  3단계 │ Claude AI 리포트 생성     → reports/report_YYYYMMDD.md
  4단계 │ 노션에 리포트 업로드

필수 .env 항목:
    NOTION_TOKEN                Notion 인테그레이션 토큰
    NOTION_PORTFOLIO_PAGE_ID    포트폴리오가 작성된 Notion 페이지 ID
    NOTION_REPORT_PARENT_ID     리포트 업로드 대상 Notion 페이지/DB ID
    TELEGRAM_API_ID           Telegram API ID
    TELEGRAM_API_HASH         Telegram API Hash
    TELEGRAM_CHANNELS         수집할 채널 목록 (쉼표 또는 공백 구분)
    CLAUDE_API_KEY            Anthropic Claude API 키

선택 .env 항목 (생략 시 기본값 적용):
    NOTION_REPORT_PARENT_TYPE  'page' 또는 'database' (기본: page)
    CLAUDE_MODEL               Claude 모델명 (기본: claude-sonnet-4-5)
    NEWS_HOURS                 뉴스 수집 시간 범위 (기본: 24)
    NEWS_MIN_LENGTH            최소 메시지 길이 (기본: 0)
    REPORT_TITLE               리포트 제목 템플릿 (기본: 'AI 투자 리포트 {date}')

Usage:
    python main.py
    python main.py --dry-run        # 실행 없이 명령어만 출력
    python main.py --hours 48       # 뉴스 수집 범위 48시간
    python main.py --skip-upload    # 노션 업로드 생략 (로컬 저장만)
"""

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


# ─────────────────────────────────────────────────────────────────────────────
# 경로 상수
# ─────────────────────────────────────────────────────────────────────────────

ROOT = Path(__file__).parent.resolve()
SKILLS_DIR = ROOT / ".claude" / "skills"

SCRIPTS = {
    "read_portfolio": SKILLS_DIR / "notion-manager"    / "scripts" / "read_portfolio.py",
    "fetch_news":     SKILLS_DIR / "telegram-crawler"  / "scripts" / "fetch_daily_news.py",
    "gen_report":     SKILLS_DIR / "ai-advisor"        / "scripts" / "generate_report.py",
    "write_report":   SKILLS_DIR / "notion-manager"    / "scripts" / "write_report.py",
}

# 중간 산출물 경로
DATA_DIR    = ROOT / "data"
NEWS_DIR    = ROOT / "news"
REPORTS_DIR = ROOT / "reports"


# ─────────────────────────────────────────────────────────────────────────────
# 환경변수 로더
# ─────────────────────────────────────────────────────────────────────────────

def load_env() -> dict[str, str]:
    """
    .env 파일을 탐색해서 로드하고, 필수 키가 모두 있는지 검증합니다.
    프로젝트 루트 → 상위 디렉토리 순으로 탐색합니다.
    """
    # python-dotenv 우선 시도
    try:
        from dotenv import load_dotenv
        for directory in [ROOT, *ROOT.parents]:
            env_path = directory / ".env"
            if env_path.exists():
                load_dotenv(env_path, override=False)
                print(f"[ENV] .env 로드: {env_path}")
                break
    except ImportError:
        # 수동 파싱 폴백
        for directory in [ROOT, *ROOT.parents]:
            env_path = directory / ".env"
            if env_path.exists():
                with open(env_path, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            key, _, val = line.partition("=")
                            os.environ.setdefault(
                                key.strip(), val.strip().strip('"').strip("'")
                            )
                print(f"[ENV] .env 로드 (수동): {env_path}")
                break

    # 필수 환경변수 검증
    required = {
        "NOTION_TOKEN":               "Notion 인테그레이션 토큰",
        "NOTION_PORTFOLIO_PAGE_ID":   "포트폴리오가 작성된 Notion 페이지 ID",
        "NOTION_REPORT_PARENT_ID":    "리포트 업로드 대상 Notion ID",
        "TELEGRAM_API_ID":            "Telegram API ID",
        "TELEGRAM_API_HASH":          "Telegram API Hash",
        "TELEGRAM_CHANNELS":          "수집할 텔레그램 채널 목록",
        "CLAUDE_API_KEY":             "Anthropic Claude API 키",
    }

    missing = {k: desc for k, desc in required.items() if not os.environ.get(k)}
    if missing:
        print("\n[ERROR] 다음 필수 환경변수가 .env에 없습니다:", file=sys.stderr)
        for key, desc in missing.items():
            print(f"  {key:<32} # {desc}", file=sys.stderr)
        print("\n.env 예시:", file=sys.stderr)
        print("  NOTION_TOKEN=secret_xxx", file=sys.stderr)
        print("  NOTION_PORTFOLIO_PAGE_ID=abc123...", file=sys.stderr)
        print("  NOTION_REPORT_PARENT_ID=def456...", file=sys.stderr)
        print("  TELEGRAM_API_ID=12345678", file=sys.stderr)
        print("  TELEGRAM_API_HASH=abcdef...", file=sys.stderr)
        print("  TELEGRAM_CHANNELS=channel1,channel2", file=sys.stderr)
        print("  CLAUDE_API_KEY=sk-ant-...", file=sys.stderr)
        sys.exit(1)

    return dict(os.environ)


def parse_channels(raw: str) -> list[str]:
    """
    쉼표 또는 공백으로 구분된 채널 문자열을 리스트로 파싱합니다.
    예) "ch1,ch2 ch3" → ["ch1", "ch2", "ch3"]
    """
    # 쉼표를 공백으로 치환 후 분리
    tokens = raw.replace(",", " ").split()
    return [t.strip() for t in tokens if t.strip()]


# ─────────────────────────────────────────────────────────────────────────────
# 파이프라인 실행 헬퍼
# ─────────────────────────────────────────────────────────────────────────────

class PipelineError(Exception):
    """파이프라인 단계 실패 시 발생"""
    pass


def run_step(
    step_num: int,
    label: str,
    cmd: list[str],
    dry_run: bool = False,
) -> None:
    """
    subprocess로 단계를 실행하고 결과를 로깅합니다.
    실패 시 PipelineError를 raise합니다.
    """
    separator = "─" * 60
    print(f"\n{separator}")
    print(f"  STEP {step_num}/4 │ {label}")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(separator)
    print(f"  $ {' '.join(str(c) for c in cmd)}\n")

    if dry_run:
        print("  [DRY-RUN] 실제 실행 생략")
        return

    t_start = datetime.now()
    result = subprocess.run(
        [sys.executable] + [str(c) for c in cmd],
        cwd=str(ROOT),
    )
    elapsed = (datetime.now() - t_start).total_seconds()

    if result.returncode != 0:
        raise PipelineError(
            f"STEP {step_num} 실패 (exit code {result.returncode}): {label}"
        )

    print(f"\n  ✅ STEP {step_num} 완료 ({elapsed:.1f}s)")


# ─────────────────────────────────────────────────────────────────────────────
# 파이프라인 단계 정의
# ─────────────────────────────────────────────────────────────────────────────

def step1_read_portfolio(env: dict, portfolio_path: Path) -> list[str]:
    """STEP 1: 노션 페이지에서 텍스트 프로필 + 표 포트폴리오 다운로드"""
    return [
        SCRIPTS["read_portfolio"],
        "--page-id", env["NOTION_PORTFOLIO_PAGE_ID"],
        "--output",  portfolio_path,
        "--pretty",
    ]


def step2_fetch_news(env: dict, news_path: Path, hours: float, min_length: int) -> list[str]:
    """STEP 2: 텔레그램 채널에서 뉴스 수집"""
    channels = parse_channels(env["TELEGRAM_CHANNELS"])
    if not channels:
        raise PipelineError("TELEGRAM_CHANNELS 값이 비어있습니다. 채널명을 하나 이상 입력하세요.")
    return [
        SCRIPTS["fetch_news"],
        "--channels", *channels,
        "--output",   news_path,
        "--hours",    str(hours),
        "--min-length", str(min_length),
    ]


def step3_generate_report(
    env: dict,
    news_path: Path,
    portfolio_path: Path,
    report_path: Path,
) -> list[str]:
    """STEP 3: Claude AI로 맞춤형 리포트 생성"""
    model = env.get("CLAUDE_MODEL", "claude-sonnet-4-5")
    return [
        SCRIPTS["gen_report"],
        "--news-file",    news_path,
        "--profile-file", portfolio_path,
        "--output",       report_path,
        "--model",        model,
    ]


def step4_write_report(env: dict, report_path: Path, report_title: str) -> list[str]:
    """STEP 4: 생성된 리포트를 노션에 업로드"""
    parent_type = env.get("NOTION_REPORT_PARENT_TYPE", "page")
    return [
        SCRIPTS["write_report"],
        "--parent-id",   env["NOTION_REPORT_PARENT_ID"],
        "--parent-type", parent_type,
        "--title",       report_title,
        "--input",       report_path,
    ]


# ─────────────────────────────────────────────────────────────────────────────
# 사전 검증
# ─────────────────────────────────────────────────────────────────────────────

def validate_scripts() -> None:
    """모든 스크립트 파일이 존재하는지 확인합니다."""
    missing = [path for path in SCRIPTS.values() if not path.exists()]
    if missing:
        print("[ERROR] 다음 스크립트 파일을 찾을 수 없습니다:", file=sys.stderr)
        for p in missing:
            print(f"  {p}", file=sys.stderr)
        print("\n스킬 디렉토리 구조를 확인하세요:", file=sys.stderr)
        print(f"  {SKILLS_DIR}", file=sys.stderr)
        sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# 메인
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="AI 금융 어드바이저 파이프라인 (텔레그램 → 노션)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
필수 .env 항목:
  NOTION_TOKEN, NOTION_PORTFOLIO_PAGE_ID, NOTION_REPORT_PARENT_ID
  TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_CHANNELS
  CLAUDE_API_KEY

선택 .env 항목:
  NOTION_REPORT_PARENT_TYPE  (기본: page)
  CLAUDE_MODEL               (기본: claude-sonnet-4-5)
  NEWS_HOURS                 (기본: 24)
  NEWS_MIN_LENGTH            (기본: 0)
  REPORT_TITLE               (기본: 'AI 투자 리포트 {date}')
        """,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="실제 실행 없이 각 단계 명령어만 출력",
    )
    parser.add_argument(
        "--hours",
        type=float,
        default=None,
        metavar="N",
        help="뉴스 수집 시간 범위 (기본: .env NEWS_HOURS 또는 24)",
    )
    parser.add_argument(
        "--skip-upload",
        action="store_true",
        help="4단계 노션 업로드를 건너뜁니다 (로컬 파일만 저장)",
    )
    args = parser.parse_args()

    # ── 배너 ──────────────────────────────────────────────────────────────────
    now = datetime.now(tz=timezone.utc)
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%Y-%m-%d %H:%M UTC")
    print("=" * 60)
    print("   🤖 AI 금융 어드바이저 파이프라인")
    print(f"   실행 시각: {time_str}")
    print("=" * 60)

    # ── 사전 검증 ─────────────────────────────────────────────────────────────
    validate_scripts()
    env = load_env()

    # ── 파라미터 확정 ─────────────────────────────────────────────────────────
    hours       = args.hours or float(env.get("NEWS_HOURS", 24))
    min_length  = int(env.get("NEWS_MIN_LENGTH", 0))
    title_tpl   = env.get("REPORT_TITLE", "AI 투자 리포트 {date}")
    report_title = title_tpl.format(date=date_str)

    # 산출물 경로
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    NEWS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    portfolio_path = DATA_DIR    / "portfolio.json"
    news_path      = NEWS_DIR    / "daily.md"
    report_path    = REPORTS_DIR / f"report_{date_str.replace('-', '')}.md"

    print(f"\n  채널:       {env['TELEGRAM_CHANNELS']}")
    print(f"  뉴스 범위:  최근 {hours}시간")
    print(f"  리포트 제목: {report_title}")
    print(f"  산출물 경로:")
    print(f"    포트폴리오 → {portfolio_path.relative_to(ROOT)}")
    print(f"    뉴스       → {news_path.relative_to(ROOT)}")
    print(f"    리포트     → {report_path.relative_to(ROOT)}")
    if args.dry_run:
        print("\n  ⚠️  DRY-RUN 모드: 명령어만 출력합니다.")
    if args.skip_upload:
        print("  ⚠️  --skip-upload: 4단계 노션 업로드를 건너뜁니다.")

    # ── 파이프라인 실행 ────────────────────────────────────────────────────────
    try:
        # STEP 1: 노션 포트폴리오 다운로드
        run_step(
            step_num=1,
            label="노션 포트폴리오 다운로드",
            cmd=step1_read_portfolio(env, portfolio_path),
            dry_run=args.dry_run,
        )

        # STEP 2: 텔레그램 뉴스 수집
        run_step(
            step_num=2,
            label=f"텔레그램 뉴스 수집 (최근 {hours}h)",
            cmd=step2_fetch_news(env, news_path, hours, min_length),
            dry_run=args.dry_run,
        )

        # STEP 3: Claude AI 리포트 생성
        run_step(
            step_num=3,
            label="Claude AI 리포트 생성",
            cmd=step3_generate_report(env, news_path, portfolio_path, report_path),
            dry_run=args.dry_run,
        )

        # STEP 4: 노션 업로드 (선택적)
        if args.skip_upload:
            print("\n" + "─" * 60)
            print("  STEP 4/4 │ 노션 업로드 [건너뜀]")
            print("─" * 60)
        else:
            run_step(
                step_num=4,
                label=f"노션 업로드 → '{report_title}'",
                cmd=step4_write_report(env, report_path, report_title),
                dry_run=args.dry_run,
            )

    except PipelineError as e:
        print(f"\n{'=' * 60}", file=sys.stderr)
        print(f"  ❌ 파이프라인 중단", file=sys.stderr)
        print(f"  {e}", file=sys.stderr)
        print(f"{'=' * 60}", file=sys.stderr)
        sys.exit(1)

    except KeyboardInterrupt:
        print("\n\n  ⚠️  사용자에 의해 중단됨.", file=sys.stderr)
        sys.exit(130)

    # ── 완료 ──────────────────────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print(f"  🎉 파이프라인 완료!")
    print(f"  리포트: {report_path.relative_to(ROOT)}")
    if not args.skip_upload and not args.dry_run:
        parent_type = env.get("NOTION_REPORT_PARENT_TYPE", "page")
        print(f"  노션 업로드: {parent_type} → {env['NOTION_REPORT_PARENT_ID']}")
    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    main()
