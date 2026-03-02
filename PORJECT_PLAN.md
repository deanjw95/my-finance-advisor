# 🤖 나만의 AI 투자 포트폴리오 에이전트 (Vibe Coding 지시서)

## 📝 프로젝트 개요
이 프로젝트는 매일 텔레그램 특정 채널의 경제/금융 뉴스를 수집하고, 사용자의 Notion 데이터베이스에 저장된 '투자 프로필 및 포트폴리오'를 기반으로 맞춤형 투자 조언(일일/주간/월간)을 생성하여 다시 Notion 페이지에 기록하는 완전 자동화 파이프라인입니다.

**[Claude Code를 위한 핵심 지침]**
* 사용자는 파이썬의 기초적인 실행만 담당하며, 모든 코드의 작성, 모듈화, Git 커밋 명령어 제공은 너(Claude Code)의 역할이다.
* 각 Phase가 끝날 때마다 정상 작동을 확인하기 위한 '테스트 방법'과 `git add`, `git commit` 명령어를 반드시 함께 제공하라.
* 모든 민감한 정보(API Key 등)는 무조건 `.env` 파일로 관리하도록 코드를 작성하라.

---

## 🏗 시스템 아키텍처 (데이터 흐름)
1. **[Trigger]** GitHub Actions가 매일 자정(00:00)에 파이썬 스크립트를 실행.
2. **[Input 1]** `notion_client`를 통해 Notion '사용자 정보 DB'에서 나이, 투자 성향, 현재 포트폴리오 정보를 읽어옴.
3. **[Input 2]** `telethon`을 통해 Telegram 채널에서 지난 24시간 동안의 시황 메시지를 긁어옴.
4. **[Process]** `claude code` (Claude API)에 수집된 텍스트와 사용자 프로필을 전달하여 맞춤형 마크다운(.md) 형태의 조언 생성.
5. **[Output]** 생성된 마크다운 텍스트를 다시 `notion_client`를 통해 Notion '일일 리포트 DB'에 새 페이지로 업로드.

---

## 🛠 기술 스택 및 환경
* **Language:** Python 3.9+
* **Libraries:** `telethon`, `google-generativeai`, `notion-client`, `python-dotenv`, `asyncio`
* **Infrastructure:** GitHub Actions (자동화 스케줄러)

---

## 📁 디렉토리 구조 (목표)
```text
my_finance_agent/
├── main.py                 # 전체 파이프라인을 실행하는 메인 스크립트
├── modules/
│   ├── __init__.py
│   ├── notion_manager.py   # 노션 DB 읽기/쓰기 관련 함수
│   ├── telegram_scraper.py # 텔레그램 메시지 수집 관련 함수
│   └── ai_analyzer.py      # Claude API 프롬프트 및 요약 로직
├── .env                    # (Git 제외) 각종 API 키 보관
├── .gitignore              # .env 등 제외 처리
└── requirements.txt        # 필요 패키지 목록
```

---

## 🚀 단계별 구현 지침 (Phase-by-Phase)

Claude Code, 아래의 Phase 순서대로 사용자에게 코드를 제시하고 구현을 도와주어라. 사용자가 다음 Phase로 넘어가자고 할 때까지 대기하라.

### [ ] Phase 0: 프로젝트 초기 세팅 및 환경 보호

1. 프로젝트 폴더 생성 및 `.gitignore` 작성 (반드시 `.env` 포함).
2. `.env` 파일의 템플릿(빈칸) 작성. (필요 변수: `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `NOTION_TOKEN`, `NOTION_PROFILE_DB_ID`, `NOTION_REPORT_DB_ID`, `CLAUDE_API_KEY`)
3. `requirements.txt` 작성.

### [ ] Phase 1: Notion API 연동 (모듈화)

1. `modules/notion_manager.py` 작성.
2. 노션에서 사용자의 프로필(나이, 성향, 포트폴리오)을 읽어오는 함수 구현.
3. 테스트용 텍스트를 노션 리포트 DB에 새 페이지로 생성하는 함수 구현.
4. *종료 후 단위 테스트 코드와 Git 커밋 명령어 제공.*

### [ ] Phase 2: Telegram 크롤러 연동 (모듈화)

1. `modules/telegram_scraper.py` 작성.
2. `telethon`을 이용해 특정 채널의 24시간 치 메시지를 텍스트로 긁어오고 1개의 문자열로 합치는 함수 구현.
3. *종료 후 단위 테스트 코드와 Git 커밋 명령어 제공.*

### [ ] Phase 3: AI 분석 엔진 연동 (모듈화)

1. `modules/ai_analyzer.py` 작성.
2. Phase 1의 '사용자 프로필' + Phase 2의 '텔레그램 텍스트'를 결합하여 완벽한 시스템 프롬프트(20년 차 월가 애널리스트 페르소나) 작성.
3. Claude API를 호출하여 마크다운(.md) 형식의 텍스트 결과를 반환하는 함수 구현.
4. *종료 후 단위 테스트 코드와 Git 커밋 명령어 제공.*

### [ ] Phase 4: Main 파이프라인 통합

1. `main.py` 작성.
2. Phase 1~3의 모듈을 순차적으로 호출하여 전체 흐름(수집 -> 분석 -> 노션 업로드)이 한 번에 실행되도록 연결.
3. *종료 후 전체 테스트 방법과 Git 커밋 명령어 제공.*

### [ ] Phase 5: GitHub Actions 자동화 세팅

1. `.github/workflows/daily_run.yml` 작성.
2. 매일 특정 시간(예: 한국 시간 00시 00분)에 `main.py`가 실행되도록 크론(cron) 설정.
3. GitHub Repository Secrets에 `.env` 값들을 등록하는 방법 사용자에게 안내.