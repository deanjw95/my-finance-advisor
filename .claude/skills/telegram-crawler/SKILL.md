---
name: telegram-crawler
description: >
  Telethon 라이브러리로 텔레그램 채널에서 지난 24시간(또는 사용자 지정 시간)의
  메시지를 수집해 .txt 또는 .md 파일로 저장하는 스킬.
  다음 상황에서 사용:
  (1) 특정 텔레그램 채널의 최신 뉴스/공지를 자동으로 수집할 때,
  (2) 여러 채널의 메시지를 하나의 파일로 묶어 AI 분석 인풋을 준비할 때,
  (3) .env의 TELEGRAM_API_ID·TELEGRAM_API_HASH를 활용한 텔레그램 자동화를 구성할 때.
---

# Telegram Crawler Skill

`fetch_daily_news.py` 스크립트 하나로 여러 텔레그램 채널의 최신 메시지를
마크다운(.md) 또는 텍스트(.txt)로 수집합니다.

## 사전 요구사항

```bash
pip install telethon python-dotenv
```

`.env` 파일에 텔레그램 API 자격증명을 설정합니다:

```
TELEGRAM_API_ID=12345678
TELEGRAM_API_HASH=abcdef1234567890abcdef1234567890
```

> 발급: https://my.telegram.org → API Development Tools → Create Application
> **최초 실행 시 휴대폰 인증이 필요합니다** (세션 파일 `.telegram_session.*` 생성됨).
> 세션 파일은 재인증 없이 이후 실행에 재사용됩니다. `.gitignore`에 추가하세요.

---

## 기본 사용법

```bash
# 단일 채널 → 마크다운 저장 (최근 24시간)
python scripts/fetch_daily_news.py \
  --channels durov \
  --output news/daily.md

# 여러 채널 → 텍스트 저장
python scripts/fetch_daily_news.py \
  --channels bloomberg_crypto coindesk \
  --output news/daily.txt

# 최근 48시간, 짧은 메시지 제외 (30자 미만 스킵)
python scripts/fetch_daily_news.py \
  --channels ch1 ch2 \
  --hours 48 \
  --min-length 30 \
  --output news/2day.md

# 채널 목록 파일 사용
python scripts/fetch_daily_news.py \
  --channels-file channels.txt \
  --output news/daily.md
```

## 채널 목록 파일 형식 (`channels.txt`)

```
# 크립토 뉴스
bloomberg_crypto
coindesk

# 시장 분석
some_private_channel_username
```

## CLI 옵션 요약

| 옵션 | 기본값 | 설명 |
|------|--------|------|
| `--channels CH [CH ...]` | — | 채널 username 목록 (공백 구분) |
| `--channels-file FILE` | — | 채널 목록 파일 (--channels와 상호 배타) |
| `--output PATH` | 필수 | 출력 파일 경로 (.md / .txt) |
| `--hours N` | 24 | 수집 시간 범위 |
| `--format auto\|md\|txt` | auto | 출력 포맷 (기본: 확장자 자동 감지) |
| `--min-length N` | 0 | N자 미만 메시지 건너뜀 |

---

## 출력 예시 (마크다운)

```markdown
# 텔레그램 일일 뉴스 수집

**수집 기간**: 2025-02-24 09:00 KST ~ 2025-02-25 09:00 KST
**총 메시지**: 42건

---

## Bloomberg Crypto  (15건)

### 2025-02-25 08:30 KST · [링크](https://t.me/bloomberg_crypto/1234)

> Bitcoin surges past $70,000 as institutional demand rises...
```

---

## 워크플로우 예시: 텔레그램 → 분석 → 노션 업로드

```bash
# 1. 텔레그램에서 뉴스 수집
python scripts/fetch_daily_news.py \
  --channels-file channels.txt \
  --output news/daily.md

# 2. Claude가 daily.md를 읽고 분석 리포트(report.md) 생성
#    (Claude Code 내에서 직접 처리)

# 3. notion-manager 스킬로 리포트 업로드
python ../notion-manager/scripts/write_report.py \
  --parent-id <NOTION_PAGE_ID> \
  --title "텔레그램 일일 뉴스 분석" \
  --input report.md
```

---

## 보안 참고사항

- `TELEGRAM_API_ID`와 `TELEGRAM_API_HASH`는 반드시 `.env`에만 저장합니다.
- 세션 파일 (`scripts/.telegram_session.*`)을 `.gitignore`에 추가합니다.
- 비공개 채널은 해당 계정이 멤버여야 접근 가능합니다.
- API 과다 호출 방지를 위해 Telethon이 자동으로 속도 제한을 처리합니다.

## 트러블슈팅

| 증상 | 원인 | 해결 |
|------|------|------|
| `FloodWaitError` | API 요청 과다 | Telethon 자동 대기 후 재시도 |
| `ChannelPrivateError` | 비공개 채널 | 해당 계정으로 채널 가입 필요 |
| `UsernameNotOccupiedError` | 잘못된 채널명 | username 재확인 (@ 제외) |
| 최초 실행 시 전화번호 요청 | 세션 없음 | 휴대폰 인증 코드 입력 (1회) |
