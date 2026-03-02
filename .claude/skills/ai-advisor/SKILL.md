---
name: ai-advisor
description: >
  Claude API를 활용해 텔레그램 뉴스와 노션 포트폴리오 데이터를 결합하여
  '20년 차 월가 베테랑 분석가' 페르소나로 노션 최적화 마크다운 투자 리포트를 생성하는 스킬.
  다음 상황에서 사용:
  (1) 텔레그램 뉴스 + 포트폴리오 데이터를 바탕으로 맞춤형 금융 리포트를 생성할 때,
  (2) Claude LLM으로 Executive Summary, 시장 인사이트, 리스크 레이더, 액션 플랜을 자동 작성할 때,
  (3) .env의 CLAUDE_API_KEY를 활용한 AI 분석 파이프라인의 핵심 단계를 실행할 때.
---

# AI Advisor Skill

`generate_report.py` 한 줄로 뉴스 + 포트폴리오 → 노션 업로드 가능한 마크다운 리포트를 생성합니다.

## 사전 요구사항

```bash
pip install anthropic python-dotenv
```

`.env` 파일에 Claude API 키를 설정합니다:

```
CLAUDE_API_KEY=sk-ant-...
```

> 발급: https://console.anthropic.com/settings/keys

---

## 기본 사용법

```bash
python scripts/generate_report.py \
  --news-file    news/daily.md \
  --profile-file data/portfolio.json \
  --output       reports/report.md
```

## 전체 옵션

```bash
python scripts/generate_report.py \
  --news-file    news/daily.md \
  --profile-file data/portfolio.json \
  --output       reports/report_$(date +%Y%m%d).md \
  --model        claude-opus-4-5 \
  --max-tokens   8192 \
  --temperature  0.3 \
  --no-metadata
```

## CLI 옵션 요약

| 옵션 | 기본값 | 설명 |
|------|--------|------|
| `--news-file PATH` | 필수 | 텔레그램 수집 뉴스 .md 파일 |
| `--profile-file PATH` | 필수 | 노션 포트폴리오 .json 파일 |
| `--output PATH` | 필수 | 생성된 리포트 저장 경로 |
| `--model MODEL` | `claude-sonnet-4-5` | Claude 모델명 |
| `--max-tokens N` | `4096` | 최대 출력 토큰 |
| `--temperature FLOAT` | `0.4` | 생성 다양성 (낮을수록 일관성↑) |
| `--no-metadata` | off | 파일 상단 생성 주석 생략 |

### 모델 선택 가이드

| 모델 | 특징 | 권장 상황 |
|------|------|-----------|
| `claude-haiku-4-5` | 매우 빠름, 저비용 | 테스트, 잦은 자동화 |
| `claude-sonnet-4-5` | 속도·품질 균형 (기본) | 일일 자동화 |
| `claude-opus-4-5` | 최고 품질, 긴 추론 | 주간/월간 심층 리포트 |

---

## 생성되는 리포트 구조

Claude는 아래 섹션을 포함한 노션 최적화 Markdown을 생성합니다:

```
# [날짜] 맞춤형 투자 리포트

## 📋 Executive Summary
## 📊 포트폴리오 현황 분석
## 🌐 시장 인사이트 (핵심 3~5개)
## ⚠️ 리스크 레이더
  ### 단기 리스크 (1주)
  ### 중기 리스크 (1개월)
  ### 장기 리스크 (3개월)
## ✅ 액션 플랜
  ### 즉시 실행
  ### 이번 주
  ### 이번 달
## ⚖️ 면책 조항
```

---

## 전체 파이프라인 (3스킬 통합)

```bash
# ① 텔레그램 뉴스 수집 (telegram-crawler)
python ../telegram-crawler/scripts/fetch_daily_news.py \
  --channels-file channels.txt \
  --output news/daily.md

# ② 노션 포트폴리오 다운로드 (notion-manager)
python ../notion-manager/scripts/read_portfolio.py \
  --database-id <NOTION_DB_ID> \
  --output data/portfolio.json --pretty

# ③ AI 리포트 생성 (ai-advisor) ← 현재 스킬
python scripts/generate_report.py \
  --news-file    news/daily.md \
  --profile-file data/portfolio.json \
  --output       reports/report.md \
  --model        claude-opus-4-5

# ④ 노션에 리포트 업로드 (notion-manager)
python ../notion-manager/scripts/write_report.py \
  --parent-id <NOTION_PAGE_ID> \
  --title "AI 투자 리포트 $(date +%Y-%m-%d)" \
  --input reports/report.md
```

---

## 보안 참고사항

- `CLAUDE_API_KEY`는 반드시 `.env`에만 저장합니다.
- `.env`를 `.gitignore`에 추가하여 키가 유출되지 않도록 합니다.
- Anthropic API 키 형식: `sk-ant-api03-...`

## 트러블슈팅

| 증상 | 원인 | 해결 |
|------|------|------|
| `CLAUDE_API_KEY not found` | .env 미설정 | .env에 키 추가 |
| `AuthenticationError` | 잘못된 API 키 | console.anthropic.com에서 키 재확인 |
| `RateLimitError` | API 한도 초과 | 잠시 후 재시도 또는 플랜 업그레이드 |
| 리포트가 짧게 잘림 | max_tokens 부족 | `--max-tokens 8192` 증가 |
