# 🛰️ 돈줄스캐너 · 독립 24시간 레이더 엔진·홈피 (`donjul-radar-engine`)

> 돈줄스캐너의 **모의투자(원형 다중 AI 레이더 관제)** 를 위한 **완전 독립 · 0원 · 24시간** 운영체계입니다.
> 기존 `donjul-api` · `Render` · `Aiven` · `nighthawk-command` 와 **영향 0% (호출 0회 · 수정 0회)** 로 분리되어 있고,
> **실돈 0원 · 계좌 연동 0건 · 출금 권한 0건 · 투자권유 문구 0건**(빨강/파랑/회색 상태 + 수치만)으로만 동작합니다.

| 구분 | 주소 |
| --- | --- |
| 🖥️ **독립 홈피 (PC 24시간 관제)** | https://wewinjps.github.io/donjul-radar-engine/ |
| 📱 돈줄스캐너 앱 (모바일) | https://wewinjps.github.io/donjul-scanner/ |
| ⚙️ GitHub Actions 실행 기록 | https://github.com/wewinjps/donjul-radar-engine/actions |
| 🗂️ 영구 원장 (서버 엔진) | [`data/ledger.json`](data/ledger.json) · [`data/market_snapshot.json`](data/market_snapshot.json) |

---

## 1. 세 가지 가동 방법 (아무거나 · 같이 켜도 서로 무영향)

### (A) 🖥️ PC 브라우저 홈피 24시간 가동 — **추천 (설치 0 · 더블클릭 0)**
1. PC 크롬/엣지에서 **https://wewinjps.github.io/donjul-radar-engine/** 를 엽니다.
2. 설정 입력 → 3트랙 버튼 중 하나만 누르면 끝.
   - **`🟢 24시간 상시 가동`** — `target=0` 무한 반복(권장 5분 간격)
   - **`🔁 N회 연속 가동`** — `가동 횟수`에 숫자를 넣으면 버튼 라벨이 `🔁 10회 연속 가동`처럼 바뀌고, 누르면 **정확히 N회만 고속 버스트(기본 3초)로 돌고 자동 정지**
   - **`⏸ 일시정지`** · **`⚡ 지금 1회 스캔`**
   - **빠른 간격 프리셋**: `즉시(3초)` · `10초` · `30초` · `1분` · `5분` · `30분` (클릭 즉시 저장 + 진행 중 카운트다운 재계산) 또는 초 단위 직접 입력(2초~6시간)
   - **금액 설정**: `시작 자본금(원)` (프리셋 `100만`·`500만`·`1,000만`·`3,000만`·`1억` + 직접 입력) · `1회 매수 방식`(자동 균등 / 1회 매수 금액(원) / 자본 대비 %) · `1회 매수 금액(원)` · `1회 매수 비중(%)`
   - **💰 자본금 반영 (입력칸 바로 아래 · 2026-12-28 #74771 수리)**: 자본금을 바꾸면 버튼이 **`💰 100만 원 반영하기`** 처럼 금색 강조 + 펄스로 바뀝니다(대기 상태일 때만). 누르면 기존 현금에 차액만 가감 — 포지션·체결·자산곡선 보존. 상단 문구도 실제 시작 자본금으로 동적으로 표시됩니다.
   - **🔄 입력 금액으로 초기화·새로 시작 (#74783)**: 2중 confirm(누적 횟수·보유·체결 초기화 안내 + JSON 자동 백업) 후 `resetLedgerWithCapital` 로 **입력한 시작 자본금 · 1회 매수 방식/금액/비중 · 가동 횟수 · 간격 · 시장 범위 · 상/하단/추적 % 그대로**, 누적 0회 · 현금 100% · 수익률 0.00% 새 원장으로 localStorage 즉시 저장. `reset_at` 타임스탬프로 서버 원장(ledger.json) 재시드가 덮어쓰지 못하게 가드(새로고침해도 유지).
   - **현금 부족 감액 차단 (치명 버그 수리)**: 보유 평가액보다 크게 줄이는 감액(예: 보유 562만·현금 438만에서 1,000만 → 100만)은 `applyCapitalChange` 가 `ok:false, reason:'insufficient_cash', minCapital` 로 거부하고 원장을 전혀 건드리지 않습니다(가짜 `+462%` 폭등 0건). UI 는 최소 가능 금액 안내 + 초기화하고 새로 시작할지 2중 확인으로 안내합니다.
   - **🔄 앱 ↔ 홈피 동일 연동 (2026-12-28 #74828)**: 홈피(`donjul-radar-engine/`)와 앱(`donjul-scanner/`)은 같은 origin 이라 **공통 localStorage 키**(`donjul_radar_ledger_v2` · `donjul_radar_settings_v2` · `donjul_radar_runtime_v1`)를 공유하고, 양쪽 모두 `storage` 이벤트 · `focus` · `visibilitychange` 에서 즉시 다시 렌더합니다(새로고침 불필요). 자동 실행은 `runtime.owner_id` 로 탭 1개만 돌리고(중복 실행 0), `reset_at` 이 서버 원장 `updated_at` 보다 최신이면 옛 서버 원장이 초기화 상태를 덮어쓰지 못합니다.
   - **☁️ 폰 ↔ PC 선택형 양방향 동기화 (`radar_sync.js` · 0원)**: Fine-grained Personal Access Token(Only select repositories → `wewinjps/donjul-radar-engine` · Repository → Contents: Read and write 만 · Actions/Secrets/Admin No access)을 **이 기기 브라우저 `localStorage['donjul_radar_sync_token']` 에만** 붙여넣기(비밀번호형 · `[토큰 삭제]` 가능) → GitHub contents API `GET/PUT data/ledger.json` 로 양방향 sync. PUT 커밋 `chore: sync radar ledger [skip ci]` · **reset_at 최신이 이김** → updated_at → total_runs · 409 SHA 충돌 1회 자동 재조회 · 401/403 한글 안내 · 자동 푸시 최소 60초 · 토큰 미설정 시 읽기 전용+JSON 백업/복원. 토큰은 코드·로그·메타·백업에 포함 0건.
   - **`시장 범위`** 전체(한국+미국) / 🇰🇷 한국장 / 🇺🇸 미국장 · **`전략 모드`** `⚡ 단타 수급 우선`(기본) / `균형` + **전략 프리셋** `⚡ 단타 설정 (+2.5% / -2% / 추적 1.5%)` · `균형 (+5% / -5% / 추적 3%)` · **`상단 목표 %` · `하단 기준 %` · `추적 정리 %` · `후보 수`**
   - **동적 수급 표시**: 원형 레이더 아래 `📊 스캔 120종목 (고정 100 + 동적 수급 KR 10 · US 10) · 준실시간(15분 Actions 기준)` 배지 + 오늘 편입된 종목명 칩 + 후보 카드 `🔥 수급TOP` 배지 + 거래량 배수 · `무료 공개 시세 기반 준실시간(Actions 15분 오프셋 / PC 브라우저 1분~5분 캐시) · 초단위 실체결은 PC 전용 KIS OpenAPI 필요` 정직 표기.
3. 켜 두면 지정 간격마다 **자동으로 7역할 스캔 → 가상 진입 → 가상 정리** 가 돌고,
   **`🔁 5회 연속 진행 중: 3 / 5회 · 다음까지 3초`** 처럼 모드가 구분된 진행 바 · **카운트다운** · **최근 하트비트 시각** 이 표시됩니다.
4. **`💡 화면 꺼짐 방지: ON`** 토글을 켜면 `navigator.wakeLock` 으로 PC 화면이 잠들지 않습니다(지원 브라우저: 크롬/엣지).
5. 새로고침(F5) · 탭을 닫았다 다시 열기 · **PC 재부팅 후에도** `auto_running: true`, 누적 횟수, 포지션, 자산곡선, 체결 로그, 입력값이 **단 1건도 리셋되지 않고 그대로 이어집니다**.
   - 저장 위치: 브라우저 `localStorage` (`donjul_radar_ledger_v2` · `donjul_radar_settings_v2` · `donjul_pc_radar_auto_v1`)
   - 보조: **`⬇ JSON 백업` / `⬆ JSON 복원` / `⬇ 거래 CSV`** 버튼, **`🗑 원장 초기화`** 는 2중 확인 + 자동 JSON 백업 후에만 실행

### (B) ⚙️ GitHub Actions 독립 서버 엔진 — **자동 (15분 오프셋 · 0원)**
- `.github/workflows/radar-24h.yml` 이 **15분 오프셋(`7,22,37,52 * * * *` → 매시 :07·:22·:37·:52)** 마다 `engine/radar_runner.py` 를 실행해
  `data/ledger.json` 에 **누적 append** 하고 저장소에 자동 커밋합니다.
  - 정각(`:00`)·30분(`:30`)은 GitHub Actions 부하 피크라 지연·누락이 잦았음(2026-12-29 실측 133분·2시간 공백) → 피크를 피하는 오프셋으로 변경.
  - 공개(public) 저장소라 GitHub Actions 표준 러너는 **무료(분 한도 없음)** · Pages 빌드 시간당 4회(소프트 상한 10회 이하) · 커밋 1회 증가분 실측 평균 약 4 KB(ledger 약 1.3 KB + snapshot 약 2.5 KB, 팩 델타 기준) → 96회/일 · 2,880회/월 · 35,040회/년 ≈ **연 150~200 MB** (GitHub 권장 1 GB 이하).
- `data/ledger.json` 의 `settings.target_runs > 0` 이고 `total_runs >= target_runs` 이면 **자동 휴면**(실행 안 함).
- 수동 실행(Actions → Run workflow): `runs`(1~20회 연속) · `interval_s` · `market` · `upper_pct` · `lower_pct` · `trail_pct` · `candidate_count` · `target_runs` · `interval_minutes` 입력 가능.
- **스캔 풀 = 코어 100종목(KR 50 + US 50) + 매 회차 동적 수급 TOP(최대 KR 10 + US 10) = 최대 120종목** + 지수 4개 (공개 시세 · API 키 0원)
  - 코어 100: 기존 44종목 전부 유지(포지션 연속성) + KR 26(삼성전자우·LG전자·KT&G·SK이노베이션·우리금융지주·삼성물산·삼성화재·HMM·고려아연·크래프톤·엔씨소프트·한화오션·HD현대중공업·현대로템·LIG넥스원·에코프로·KODEX 200·KODEX 코스닥150·한화에어로스페이스·HD한국조선해양·한국항공우주·포스코퓨처엠·삼성중공업·LG이노텍·SK텔레콤·KT) + US 30(INTC·ADBE·CSCO·QCOM·TXN·MU·UBER·PYPL·BRK-B·BAC·WFC·GS·MA·JNJ·ABBV·PG·KO·PEP·WMT·HD·CVX·BA·CAT·GE·SPY·QQQ·IWM·SOXX·GLD·MCD) — 전수 Yahoo chart HTTP 200 실측 검증.
  - **동적 수급 편입(준실시간 · 0원)**: 매 회차 실행 때마다 무료 공개 순위를 가볍게 1회 조회 → 중복(코어)·우선주·스팩·리츠·ETF/ETN·동전주·저유동성·관리/거래정지 종목을 걸러 코어 밖 **수급 상위 종목만** 자동 편입.
    - KR: `stock.naver.com` 공개 순위 API — **거래대금(tradingValueDesc) 4 + 거래량(tradingVolumeDesc) 3 + 상승률(changeRateDescUpAll) 3** (KOSPI·KOSDAQ × 3 = 6요청) · 거래대금 50억+ · 1,000원+ · 거래량 10만주+
    - US: Yahoo Finance 공개 screener — **most_actives(거래량) 6 + day_gainers(상승률) 4** (2요청) · EQUITY · Nasdaq/NYSE · $3+ · 거래량 100만+ · 시총 $1B+
    - **완벽 폴백**: 동적 소스가 403/429/타임아웃이면 해당 시장 동적 슬롯만 조용히 건너뛰고 **코어 100종목으로 정상 실행** → `dynamic_summary.sources_status` 에 `ok`/`partial`/`fallback` 정직 기록.
    - **보유 포지션 절대 탈락 0**: 코어 밖 보유 종목은 `source:"held"` 로 끝까지 포함(총합 ≤ 120 보장 · 보유 1종목이면 그 시장 동적 슬롯이 9로 줄어 120 상한 유지).
    - 실패 종목은 **직전 스냅샷 폴백**(`fallback:true` · 가격 변동 0 · `fallback_symbols` 기록).
  - 스냅샷 `quotes[]` 각 항목에 `source: core | dynamic_kr | dynamic_us | held` · `dynamic_summary`(base_count·dynamic_kr·dynamic_us·dynamic_symbols·sources_status·updated_at) · `fetch_stats`(요청·재시도·429·5xx·소요초) 기록.
  - **429 방어**: 전역 간격 제한 `0.28초/요청` + 워커 4 + 429/5xx 지수 백오프 재시도 1~2회(429 시 간격 확대·전 워커 일시정지, 8회 넘으면 재시도 중단 후 스냅샷 폴백). 실측 139요청 · **429 0건** · 약 42초.
  - **⚡ 단타 수급 우선(`strategy_mode: scalp_flow` · 기본) / 균형(`balanced`)**: scalp_flow 는 후보 정렬 점수에 FLOW(거래량 배수·일변동성·당일 등락률) 비중을 크게 올리고 `dynamic_kr|dynamic_us` 에 **+15 가산**, 과열(당일 +12%·RSI 78·20일선 +25% 이격)은 정렬 상한 25점 → 7역할 RISK 보류는 그대로 유지하면서 비과열 수급주가 TOP 6 로 올라옵니다. 전략 프리셋 `⚡ 단타(+2.5% / -2% / 추적 1.5%)` · `균형(+5% / -5% / 추적 3%)`.
- 시세를 못 받으면 **정직하게 `STALE` 표기 + 자산 변동 0원**(가짜 수익률 생성 금지).
- 이 서버 원장은 홈피 하단 **「독립 서버 엔진 원장」** 카드와 돈줄스캐너 앱에서 함께 보입니다.

### (C) 💻 PC 로컬 원클릭 실행 (선택 · Python만 있으면 됨 · 추가 설치 0건)
- Windows: 저장소를 내려받아 **`start_24h.bat` 더블클릭** → 로컬 엔진이 30분마다 돌고 `data/ledger.json` 에 영구 누적 저장 + 브라우저로 `http://127.0.0.1:8787/index.html` 자동 오픈.
- 직접 실행:
  ```bash
  python run_local_24h.py                                   # 5분 기본 · 무한(24시간 상시)
  python run_local_24h.py --interval-seconds 3 --runs 100   # 3초 고속 버스트 100회
  python run_local_24h.py --capital-krw 5000000 --order-mode amount --order-amount-krw 500000
  python run_local_24h.py --capital-krw 30000000 --order-mode pct --order-pct 10
  python run_local_24h.py --once                             # 지금 1회만
  ```
- `workflow_dispatch`(Actions 수동 실행) 입력: `runs` · `interval_s` · `market` · `upper_pct` · `lower_pct` · `trail_pct` · `candidate_count` · `target_runs` · `interval_minutes` · `interval_seconds` · `capital_krw` · `order_mode` · `order_amount_krw` · `order_pct` · `strategy_mode`(scalp_flow / balanced)
- 표준 라이브러리만 사용(`urllib` · `http.server`) — `pip install` 0건.

---

## 2. 영구 보존 (리셋 0건) — 어떻게 지켜지나

| 층 | 저장소 | 내용 |
| --- | --- | --- |
| 🖥️ PC 홈피 로컬 원장 | `localStorage["donjul_radar_ledger_v2"]` | 누적 횟수 · 현금 · 포지션 · 체결 내역 · 자산곡선 · 일별 자산 · 최근 7역할 판정 · 후보 |
| ⚙️ 설정 입력값 | `localStorage["donjul_radar_settings_v2"]` | 가동 횟수 · 간격 · 시장 범위 · 상단/하단/추적/후보수 (입력 즉시 저장) |
| 🔁 가동 상태 | `localStorage["donjul_pc_radar_auto_v1"]` | `auto_running` · 다음 실행 시각 · 이번 가동 진행 수 · 하트비트 · 화면꺼짐방지 |
| 🛰️ 서버 원장 | 저장소 `data/ledger.json` (Actions 가 커밋) | 실행할 때마다 **덮어쓰지 않고 누적** (초기화는 `--reset` 수동 플래그 + 자동 백업 시에만) |
| 💾 백업 | `⬇ JSON 백업` 버튼 / `data/backups/` | 복원(`⬆ JSON 복원`) · CSV 내보내기 |

> 처음 홈피를 열면 로컬 원장이 비어 있을 때 **독립 서버 원장을 그대로 이어받아** 시작합니다.
> 이 기기(localStorage)에 이미 다른 원장이 있으면 서버 원장으로 덮어쓰지 않습니다 — 홈피 맨 아래 **「🛰️ 독립 서버 엔진 원장」** 카드의 비교줄(`🛰️ 서버 원장 N회 · X만원` vs `📱 이 기기 화면 M회 · Y만원`)에서 차이를 확인하고 **`⬇ 서버 원장 불러오기 (이 기기 원장 백업 후)`** 버튼을 누르면 이 기기 원장을 JSON 백업으로 내려받은 뒤 서버 원장으로 맞춥니다(서버 원장은 변경되지 않음).

---

## 3. 7역할 · 원칙

- **7역할**: `MACRO`(시장·거시) · `CHART`(차트·추세) · `FLOW`(수급·변동성) · `TIMEMACHINE`(10,000회 몬테카를로 확률 검증) · `RISK`(리스크·하한 감시) · `EXECUTOR`(모의 집행) · `AUDITOR`(성과 감사)
- **합의 색**: 빨강(상승 우위) · 파랑(하락 우위) · 중립 — 문구는 상태와 수치만 사용, **투자권유 표현 0건**(감사 역할이 매 회차 금지 단어 검사)
- **가상 규칙**: 시작 자본 `10,000,000원`(2026-12-28) · 가상 진입/청산 · 비용 가상 반영(매수 0.03% / 매도 KR 0.23% · US 0.03%) · 일일 -3% 손실 한도 시 당일 진입 중단 · 최대 가상 포지션 = 후보 수
- **가상 정리 조건**: 상단 목표 도달 · 하단 기준 도달 · 고점 대비 추적 정리 도달
- **절대 안전**: 실주문 0건 · 계좌 연동 0건 · 출금 권한 0건 · 실돈 0원

---

## 4. 파일 구조

```
donjul-radar-engine/
├─ .github/workflows/radar-24h.yml   ⚙️ 15분 오프셋 자동 + 수동 실행(workflow_dispatch)
├─ engine/radar_runner.py            🐍 독립 엔진(표준 라이브러리 · Yahoo 공개 시세)
├─ radar_core.js                     🧠 브라우저·앱 공용 JS 엔진(같은 공식)
├─ index.html · home.css · home.js   🖥️ PC 와이드 24시간 관제 홈피
├─ run_local_24h.py · start_24h.bat  💻 PC 로컬 24시간 원클릭 실행
├─ data/ledger.json                  🗂️ 서버 원장 (누적 · Actions 커밋)
├─ data/market_snapshot.json         📊 최신 시세 스냅샷 (15분 오프셋마다 갱신)
├─ data/backups/                     💾 초기화 전 자동 백업
└─ README.md
```

---

## 5. ♻️ 1년(365일·525,600회) 무중단 용량 안전 설계 (실측)

| 항목 | 상한/규칙 | 크기 |
| --- | --- | --- |
| `stats` (누적 카운터) | `total_runs`·`first_started_at`·`active_days`·`wins`·`losses`·`closed_trades`·`realized_pnl_krw`·`total_fees_krw`·`peak_equity_krw`·`max_drawdown_pct`·`archived_trade_count` — **O(1) 영구** (절대 손실/리셋 없음) | < 1 KB |
| `daily_summary[]` | 하루 1행 롤업(open/close/high/low/runs/trades/wins/losses/pnl_krw) · **최대 365행** | ~50 KB |
| `monthly_summary[]` | 365행 초과 시 가장 오래된 달을 **무손실 승격** · 월 1행 · **최대 120행(10년)** | ~18 KB |
| `equity_curve[]` | **최대 500포인트** 자동 다운샘플링(첫·최근 유지, 중간 균등 병합) | ~35 KB |
| `trades[]` | **최근 300건 롤링** (밀려나는 건 `stats`·`daily_summary`·`monthly_summary`에 100% 반영) | ~112 KB |
| `run_log[]` (logs) | **최근 100줄 롤링** | ~23 KB |
| `positions` · `last_radar` · `candidates` | 현재 상태만 (최대 20 후보) | ~22 KB |

**실측(시뮬레이션 결과 · 2026-12-28)**

| 시뮬레이션 | JS(`radar_core.js`) | Python(`radar_runner.py`) |
| --- | --- | --- |
| 1,440회 = 30일 × 30분 | **195.3 KB** (체결 300 롤링 · 누적 청산 1,637 · archived 1,337) | **195.9 KB** (청산 1,605 · archived 1,305) |
| 5,000회 연속 | **189.8 KB** | ~190 KB |
| **365일 풀스펙**(daily 365 + monthly 109 + 곡선 500 + 체결 300 + 로그 100) | **263.5 KB (5,000 KB의 5.27%)** | **264.0 KB (5.28%)** |

→ **어떤 경우에도 300 KB 미만** (localStorage 5 MB의 약 5~6% · 1년≈525,600회 무중단에도 동일 크기 유지).

- **QuotaExceededError 방어**: `localStorage.setItem` 실패 시 `trades 300→150→80→30` · `equity_curve 500→250→120→60` · `run_log 100→40→20→10` 로 자동 축소 재시도 — **통계·포지션·설정은 절대 보존**
- **저장 용량 게이지**(홈피): `용량 안전: XX.X KB / 5,000 KB (X.X%) · 자동 압축 ON · 365일/525,600회 무제한 · 429 백오프 ON` (70% 이상이면 경고 배지)
- **외부 시세 429 차단 원천 방어**: 시세 캐시 TTL **장중 60초+ / 장외·주말 10분+**(백오프 중엔 외부 호출 생략) · **HTTP 429/연속 오류 시 지수 백오프 60s → 120s → 300s → 900s** 후 직전 스냅샷(정직하게 `SNAPSHOT` 표기)으로 자동 루프 지속 — 에러로 멈추지 않음
- **GitHub 원장 비대화 방지**: `data/ledger.json` 도 **≤ 300 KB 상한 유지**(compact JSON · 동일 롤업 규칙) · Actions 는 2,880커밋/월(15분 오프셋 · 96회/일)이어도 public repo 무료(분 제한 없음) · 저장소 누적 증가 실측 평균 약 4 KB/회 → 연 150~200 MB 수준(GitHub 권장 1 GB 이하 · 필요 시 `git gc` / shallow clone 안내)
- **단일 시스템 완전 격리**: `donjul-radar-engine` + `donjul-scanner` 레이더 모듈만 사용. `donjul-api` · `Aiven` · `Render` · `nighthawk-command` 호출 0회 · 수정 0회 · localStorage 키는 `donjul_radar_*` 5종뿐(타 앱 키 공유 0건)

---

## 6. 보안 · 한계 (정직 표기)

- 🔒 공개 저장소에 **비밀번호 · 토큰 · API 키 평문 0건** (로그인·결제·계좌 정보 없음, API 키 자체를 쓰지 않음)
- 🧾 GitHub Actions `schedule` 은 GitHub 부하에 따라 **실제 실행이 몇 분~십수 분 늦어질 수 있고, 부하가 크면 일부 예약이 누락(병합)될 수 있음** — SLA 없음. 15분 오프셋(`:07·:22·:37·:52`)은 정각·30분 피크를 피하는 보완일 뿐 보장은 아님(2026-12-29 이전 30분 cron 실측: 예약 48회 중 21회만 생성 · 133분·2시간 공백 발생)
- 📉 공개 시세는 **지연·장외·휴장일 값**일 수 있고, 한국/미국 장 시간 외에는 마지막 종가 기준으로 판정합니다
- 🎮 **모의투자 전용** — 실제 수익·실거래와 무관하며, 점검용(투자 권유 아님)입니다
- 🖥️ PC 브라우저 자동 순환은 **그 탭이 열려 있는 동안** 돌고, 탭을 닫으면 멈춥니다(다시 열면 이어서 복구). 브라우저 자체의 절전 정책은 Windows 전원 설정에서도 "고성능/절전 안 함"을 함께 권장합니다.
