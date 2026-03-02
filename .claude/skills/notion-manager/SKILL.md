---
name: notion-manager
description: >
  노션(Notion) API를 통해 단일 페이지에서 텍스트 프로필과 포트폴리오 표를 읽어오거나,
  분석된 마크다운 리포트를 노션 페이지로 업로드하는 스킬.
  다음 상황에서 사용:
  (1) 노션 페이지의 텍스트 블록과 일반 표(Simple Table)에서 프로필·포트폴리오를 읽어올 때,
  (2) 분석 결과나 보고서(마크다운)를 노션 페이지로 업로드·업데이트할 때,
  (3) .env의 NOTION_TOKEN을 활용한 노션 자동화 워크플로우를 구성할 때.
---

# Notion Manager Skill

노션 API 자동화를 위한 두 스크립트를 제공합니다.

## 사전 요구사항

```bash
pip install notion-client python-dotenv
```

`.env` 파일에 노션 토큰을 설정합니다:

```
NOTION_TOKEN=secret_xxxxxxxxxxxxxxxxxxxx
```

> 토큰 발급: 노션 개발자 포털(notion.so/my-integrations) → New integration → Internal Integration Token
> 연동할 페이지에서 **Connections → 인테그레이션 추가** 필수.

---

## 스크립트 1: read_portfolio.py — 페이지 리더

노션 단일 **페이지(Page)** 안의 텍스트 블록과 일반 표(Simple Table)를 읽어
AI 분석용 JSON으로 저장합니다.

### 노션 페이지 구성 방법

```
[노션 페이지 예시]
─────────────────────────────────────
# 홍길동 프로필
투자 성향: 공격형
목표 수익률: 연 15%
투자 가능 기간: 5년

| 종목  | 수량 | 평균단가 | 현재가 | 비중  |
|-------|------|----------|--------|-------|
| AAPL  | 10   | 170      | 185    | 30%   |
| BTC   | 0.5  | 60000    | 68000  | 40%   |
| 삼성  | 50   | 72000    | 75000  | 30%   |
─────────────────────────────────────
```

- **텍스트 블록** (H1~H3, 단락, 불릿 등) → `profile` 필드로 추출
- **일반 표** → 첫 행을 헤더로 사용해 `portfolio` 필드로 추출

### 기본 사용법

```bash
# stdout 출력
python scripts/read_portfolio.py --page-id <PAGE_ID>

# 파일로 저장 (pretty-print)
python scripts/read_portfolio.py --page-id <PAGE_ID> --output data/portfolio.json --pretty
```

### 옵션

| 옵션 | 설명 |
|------|------|
| `--page-id` | 노션 페이지 ID (32자 hex 또는 전체 URL) |
| `--output` | 저장할 JSON 파일 경로 (생략 시 stdout) |
| `--pretty` | JSON 들여쓰기 출력 |

### 출력 예시

```json
{
  "profile": "# 홍길동 프로필\n투자 성향: 공격형\n목표 수익률: 연 15%\n투자 가능 기간: 5년",
  "portfolio": [
    {"종목": "AAPL", "수량": "10", "평균단가": "170", "현재가": "185", "비중": "30%"},
    {"종목": "BTC",  "수량": "0.5","평균단가": "60000","현재가": "68000","비중": "40%"}
  ]
}
```

### 지원 블록 타입 (profile 추출 대상)

| 블록 타입 | 마크다운 변환 |
|-----------|--------------|
| `heading_1` | `# 제목` |
| `heading_2` | `## 제목` |
| `heading_3` | `### 제목` |
| `paragraph` | 일반 텍스트 |
| `bulleted_list_item` | `• 항목` |
| `numbered_list_item` | `- 항목` |
| `quote` | `> 인용` |
| `callout` | `💡 콜아웃` |
| `to_do` | `[x] / [ ] 항목` |
| `divider` | `---` |

---

## 스크립트 2: write_report.py — 마크다운 업로더

마크다운 파일을 노션 블록으로 변환하여 페이지를 생성하거나 기존 페이지를 업데이트합니다.

### 지원 마크다운 요소

`# H1`, `## H2`, `### H3`, 단락, `**굵게**`, `*기울임*`, `` `코드` ``, `[링크](url)`,
`- 목록`, `1. 순서목록`, `- [x] 체크박스`, `> 인용`, ` ``` 코드블록 ``` `, `---` 구분선

### 기본 사용법

```bash
# 1) 부모 페이지 하위에 새 페이지 생성
python scripts/write_report.py \
  --parent-id <PARENT_PAGE_ID> \
  --title "2024년 재무 분석 리포트" \
  --input report.md

# 2) DB에 새 항목(페이지)으로 추가
python scripts/write_report.py \
  --parent-id <DATABASE_ID> \
  --parent-type database \
  --title "월간 리포트" \
  --input report.md

# 3) 기존 페이지 내용 덮어쓰기
python scripts/write_report.py \
  --page-id <EXISTING_PAGE_ID> \
  --input report.md
```

### 옵션

| 옵션 | 설명 |
|------|------|
| `--parent-id` | 부모 ID (새 페이지 생성 시 사용, `--page-id`와 상호 배타) |
| `--parent-type` | `page`(기본) 또는 `database` |
| `--page-id` | 기존 페이지 ID (덮어쓰기 시 사용) |
| `--title` | 새 페이지 제목 (기본: "Report") |
| `--input` | 업로드할 마크다운 파일 경로 |

---

## 워크플로우 예시

### 포트폴리오 읽기 → 분석 → 리포트 업로드

```bash
# 1. 노션 페이지에서 포트폴리오 읽기
python scripts/read_portfolio.py \
  --page-id <PAGE_ID> \
  --output data/portfolio.json --pretty

# 2. Claude가 portfolio.json을 분석하여 report.md 생성

# 3. 분석 결과를 노션에 업로드
python scripts/write_report.py \
  --parent-id <PARENT_PAGE_ID> \
  --title "포트폴리오 분석 결과" \
  --input report.md
```

---

## 보안 참고사항

- `NOTION_TOKEN`은 반드시 `.env` 파일에만 저장하고 코드에 하드코딩하지 않습니다.
- `.env`를 `.gitignore`에 추가하여 토큰이 버전 관리에 포함되지 않도록 합니다.
- 인테그레이션은 필요한 DB/페이지에만 최소 권한으로 추가합니다.

## ID 확인 방법

- **Page ID**: 노션 페이지 URL의 마지막 32자 hex 문자열
  `https://notion.so/workspace/Page-Title-[PAGE_ID]`
  또는 전체 URL을 그대로 붙여넣어도 자동 파싱됩니다.
