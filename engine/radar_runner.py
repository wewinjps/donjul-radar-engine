#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🛰️ 돈줄스캐너 — 독립 24시간 모의투자 레이더 엔진 (standalone · 0원 · 표준 라이브러리 전용)

  · 기존 donjul-api · Render · Aiven · nighthawk-command 와 **완전 분리** (호출 0회 · 수정 0회)
  · 데이터: Yahoo Finance 공개 chart API (API 키 불필요 · 무료)
  · 실돈 0원 · 계좌 연동 0건 · 출금 권한 0건 · 투자권유 문구 0건 (빨강/파랑/회색 상태 + 수치만)
  · 영구 원장 data/ledger.json — 실행할 때마다 덮어쓰지 않고 **누적 append/갱신** (리셋 금지)
  · 매 실행마다 data/market_snapshot.json (최신 시세 스냅샷) 도 함께 저장 — 홈피/앱의 PC 로컬 스캔용
  · 초기화는 `--reset` 수동 플래그로만. 초기화 전 data/backups/ 에 자동 백업.

사용 예:
  python3 engine/radar_runner.py --runs 1
  python3 engine/radar_runner.py --runs 3 --interval-s 5 --market ALL
  python3 engine/radar_runner.py --reset
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import math
import os
import random
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ENGINE_VERSION = "1.1.0"
SCHEMA_LEDGER = "donjul-radar-ledger-v2"
SCHEMA_SNAPSHOT = "donjul-radar-snapshot-v1"
CAPITAL_KRW = 10_000_000
START_DATE = "2026-12-28"
KST = dt.timezone(dt.timedelta(hours=9))

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
DEFAULT_DATA_DIR = os.path.join(REPO_ROOT, "data")

# ── 유니버스 (한국 KOSPI/KOSDAQ 대표 + 미국 대표 + 지수 · 전부 공개 시세) ─────────────
UNIVERSE = [
    # ── 코어 고정 풀 100종목 (KR 50 + US 50) — 기존 44종목 전부 유지(포지션 연속성) + 검증 추가 ──
    # yahoo symbol, code, 한글명, market, kind
    # [KR 24 기존]
    ("005930.KS", "005930", "삼성전자", "KR", "KOSPI"),
    ("000660.KS", "000660", "SK하이닉스", "KR", "KOSPI"),
    ("373220.KS", "373220", "LG에너지솔루션", "KR", "KOSPI"),
    ("207940.KS", "207940", "삼성바이오로직스", "KR", "KOSPI"),
    ("005380.KS", "005380", "현대차", "KR", "KOSPI"),
    ("000270.KS", "000270", "기아", "KR", "KOSPI"),
    ("035420.KS", "035420", "NAVER", "KR", "KOSPI"),
    ("035720.KS", "035720", "카카오", "KR", "KOSPI"),
    ("068270.KS", "068270", "셀트리온", "KR", "KOSPI"),
    ("051910.KS", "051910", "LG화학", "KR", "KOSPI"),
    ("006400.KS", "006400", "삼성SDI", "KR", "KOSPI"),
    ("105560.KS", "105560", "KB금융", "KR", "KOSPI"),
    ("055550.KS", "055550", "신한지주", "KR", "KOSPI"),
    ("012330.KS", "012330", "현대모비스", "KR", "KOSPI"),
    ("005490.KS", "005490", "POSCO홀딩스", "KR", "KOSPI"),
    ("015760.KS", "015760", "한국전력", "KR", "KOSPI"),
    ("034020.KS", "034020", "두산에너빌리티", "KR", "KOSPI"),
    ("009150.KS", "009150", "삼성전기", "KR", "KOSPI"),
    ("086790.KS", "086790", "하나금융지주", "KR", "KOSPI"),
    ("032830.KS", "032830", "삼성생명", "KR", "KOSPI"),
    ("247540.KQ", "247540", "에코프로비엠", "KR", "KOSDAQ"),
    ("196170.KQ", "196170", "알테오젠", "KR", "KOSDAQ"),
    ("028300.KQ", "028300", "HLB", "KR", "KOSDAQ"),
    ("277810.KQ", "277810", "레인보우로보틱스", "KR", "KOSDAQ"),
    # [KR 26 추가 — 2026-12-28 Yahoo 실측 200 검증]
    ("005935.KS", "005935", "삼성전자우", "KR", "KOSPI"),
    ("066570.KS", "066570", "LG전자", "KR", "KOSPI"),
    ("033780.KS", "033780", "KT&G", "KR", "KOSPI"),
    ("096770.KS", "096770", "SK이노베이션", "KR", "KOSPI"),
    ("316140.KS", "316140", "우리금융지주", "KR", "KOSPI"),
    ("028260.KS", "028260", "삼성물산", "KR", "KOSPI"),
    ("000810.KS", "000810", "삼성화재", "KR", "KOSPI"),
    ("011200.KS", "011200", "HMM", "KR", "KOSPI"),
    ("010130.KS", "010130", "고려아연", "KR", "KOSPI"),
    ("259960.KS", "259960", "크래프톤", "KR", "KOSPI"),
    ("036570.KS", "036570", "엔씨소프트", "KR", "KOSPI"),
    ("042660.KS", "042660", "한화오션", "KR", "KOSPI"),
    ("329180.KS", "329180", "HD현대중공업", "KR", "KOSPI"),
    ("064350.KS", "064350", "현대로템", "KR", "KOSPI"),
    ("079550.KS", "079550", "LIG넥스원", "KR", "KOSPI"),
    ("086520.KQ", "086520", "에코프로", "KR", "KOSDAQ"),
    ("069500.KS", "069500", "KODEX 200", "KR", "ETF"),
    ("229200.KS", "229200", "KODEX 코스닥150", "KR", "ETF"),
    ("012450.KS", "012450", "한화에어로스페이스", "KR", "KOSPI"),
    ("009540.KS", "009540", "HD한국조선해양", "KR", "KOSPI"),
    ("047810.KS", "047810", "한국항공우주", "KR", "KOSPI"),
    ("003670.KS", "003670", "포스코퓨처엠", "KR", "KOSPI"),
    ("010140.KS", "010140", "삼성중공업", "KR", "KOSPI"),
    ("011070.KS", "011070", "LG이노텍", "KR", "KOSPI"),
    ("017670.KS", "017670", "SK텔레콤", "KR", "KOSPI"),
    ("030200.KS", "030200", "KT", "KR", "KOSPI"),
    # [US 20 기존]
    ("AAPL", "AAPL", "Apple", "US", "NASDAQ"),
    ("MSFT", "MSFT", "Microsoft", "US", "NASDAQ"),
    ("NVDA", "NVDA", "NVIDIA", "US", "NASDAQ"),
    ("AMZN", "AMZN", "Amazon", "US", "NASDAQ"),
    ("GOOGL", "GOOGL", "Alphabet", "US", "NASDAQ"),
    ("META", "META", "Meta Platforms", "US", "NASDAQ"),
    ("TSLA", "TSLA", "Tesla", "US", "NASDAQ"),
    ("AVGO", "AVGO", "Broadcom", "US", "NASDAQ"),
    ("AMD", "AMD", "AMD", "US", "NASDAQ"),
    ("NFLX", "NFLX", "Netflix", "US", "NASDAQ"),
    ("PLTR", "PLTR", "Palantir", "US", "NASDAQ"),
    ("COIN", "COIN", "Coinbase", "US", "NASDAQ"),
    ("JPM", "JPM", "JPMorgan Chase", "US", "NYSE"),
    ("V", "V", "Visa", "US", "NYSE"),
    ("LLY", "LLY", "Eli Lilly", "US", "NYSE"),
    ("UNH", "UNH", "UnitedHealth", "US", "NYSE"),
    ("XOM", "XOM", "ExxonMobil", "US", "NYSE"),
    ("COST", "COST", "Costco", "US", "NASDAQ"),
    ("ORCL", "ORCL", "Oracle", "US", "NYSE"),
    ("CRM", "CRM", "Salesforce", "US", "NYSE"),
    # [US 30 추가 — 2026-12-28 Yahoo 실측 200 검증]
    ("INTC", "INTC", "Intel", "US", "NASDAQ"),
    ("ADBE", "ADBE", "Adobe", "US", "NASDAQ"),
    ("CSCO", "CSCO", "Cisco", "US", "NASDAQ"),
    ("QCOM", "QCOM", "Qualcomm", "US", "NASDAQ"),
    ("TXN", "TXN", "Texas Instruments", "US", "NASDAQ"),
    ("MU", "MU", "Micron", "US", "NASDAQ"),
    ("UBER", "UBER", "Uber", "US", "NYSE"),
    ("PYPL", "PYPL", "PayPal", "US", "NASDAQ"),
    ("BRK-B", "BRK-B", "Berkshire Hathaway B", "US", "NYSE"),
    ("BAC", "BAC", "Bank of America", "US", "NYSE"),
    ("WFC", "WFC", "Wells Fargo", "US", "NYSE"),
    ("GS", "GS", "Goldman Sachs", "US", "NYSE"),
    ("MA", "MA", "Mastercard", "US", "NYSE"),
    ("JNJ", "JNJ", "Johnson & Johnson", "US", "NYSE"),
    ("ABBV", "ABBV", "AbbVie", "US", "NYSE"),
    ("PG", "PG", "Procter & Gamble", "US", "NYSE"),
    ("KO", "KO", "Coca-Cola", "US", "NYSE"),
    ("PEP", "PEP", "PepsiCo", "US", "NASDAQ"),
    ("WMT", "WMT", "Walmart", "US", "NYSE"),
    ("HD", "HD", "Home Depot", "US", "NYSE"),
    ("CVX", "CVX", "Chevron", "US", "NYSE"),
    ("BA", "BA", "Boeing", "US", "NYSE"),
    ("CAT", "CAT", "Caterpillar", "US", "NYSE"),
    ("GE", "GE", "GE Aerospace", "US", "NYSE"),
    ("SPY", "SPY", "SPDR S&P 500 ETF", "US", "ETF"),
    ("QQQ", "QQQ", "Invesco QQQ", "US", "ETF"),
    ("IWM", "IWM", "iShares Russell 2000", "US", "ETF"),
    ("SOXX", "SOXX", "iShares Semiconductor", "US", "ETF"),
    ("GLD", "GLD", "SPDR Gold Shares", "US", "ETF"),
    ("MCD", "MCD", "McDonald's", "US", "NYSE"),
]

# ── 동적 수급 편입 (매 회차 무료 공개 순위에서 자동 편입 · 코어 100 불변 · 총합 ≤ 120) ──
DYNAMIC_KR_MAX = 10          # 한국 동적 수급 슬롯 최대 +10
DYNAMIC_US_MAX = 10          # 미국 동적 수급 슬롯 최대 +10
DYNAMIC_EXTRA_CANDIDATES = 3 # 실패 대비 예비 후보(시장별) — 상한(120)에는 포함되지 않음
TOTAL_SCAN_CAP = 120         # 코어 100 + 동적 20 상한
SNAPSHOT_BARS = 70           # 스냅샷 closes/volumes 최근 70개만 유지 (sma60·rsi14·vol_ratio·타임머신 충분)

# 무료 공개 순위 소스 (0원 · API 키 0)
NAVER_RANK_URL = ("https://stock.naver.com/api/domestic/market/stock/ranking"
                  "?exchangeType=krx&index=0&size=30&listingType=%s&marketType=%s")
NAVER_RANK_KEYS = ("tradingValueDesc", "tradingVolumeDesc", "changeRateDescUpAll")   # 거래대금 · 거래량 · 상승률
YAHOO_SCREENER_URL = ("https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved"
                      "?scrIds=%s&count=30&start=0")
YAHOO_SCREENER_IDS = (("most_actives", "거래량"), ("day_gainers", "상승률"))

KR_ETF_NAME_PREFIXES = ("KODEX", "TIGER", "ARIRANG", "KBSTAR", "HANARO", "SOL", "ACE", "PLUS",
                        "RISE", "TIMEFOLIO", "히어로즈", "파워", "마이다스", "WOORI", "BNK")
KR_ETF_NAME_WORDS = ("레버리지", "인버스", "선물", "ETN", "합성", "커버드콜", "채권", "금리")
KR_MIN_PRICE = 1000.0            # 동전주 제외 (1,000원 미만)
KR_MIN_TRADING_VALUE = 5.0e9     # 저유동성 제외 (거래대금 50억 미만)
KR_MIN_VOLUME = 100_000          # 거래량 10만주 미만 제외
US_MIN_PRICE = 3.0               # 동전주 제외 ($3 미만)
US_MIN_VOLUME = 1_000_000        # 저유동성 제외 (100만주 미만)
US_MIN_MCAP = 1.0e9              # 초소형주 제외 ($1B 미만)
US_EXCHANGES = ("NMS", "NGM", "NCM", "NYQ")   # Nasdaq / NYSE 정규 상장만 (OTC 제외)

INDICES = [
    ("^KS11", "KOSPI", "KR"),
    ("^KQ11", "KOSDAQ", "KR"),
    ("^GSPC", "S&P 500", "US"),
    ("^IXIC", "NASDAQ", "US"),
]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")

# 투자권유·과장 표현 0건 — 감사(AUDITOR)가 매 실행마다 검사
FORBIDDEN_WORDS = [
    "매수하세요", "매도하세요", "매수 추천", "매도 추천", "강력 추천", "강력추천",
    "수익 보장", "수익보장", "원금 보장", "원금보장", "확정 수익", "확정수익",
    "투자 권유합니다", "투자권유합니다", "무조건 오릅니다", "급등 확실",
    "매수 신호", "매도 신호", "지금 사세요", "풀매수",
]

BUY_FEE_PCT = 0.03          # 가상 체결 비용(편도) %
SELL_FEE_PCT_KR = 0.23      # 한국장 매도 비용(수수료+거래세) %
SELL_FEE_PCT_US = 0.03      # 미국장 매도 비용 %

DEFAULT_SETTINGS = {
    "target_runs": 0,          # 0 = 24시간 무한 상시
    "interval_minutes": 30,    # 권장 실행 간격(분)
    "interval_seconds": 300,   # 실행 간격(초) — 3초 고속 버스트 ~ 21600초
    "upper_pct": 5.0,          # 상단 목표 %
    "lower_pct": -5.0,         # 하단 기준 %
    "trail_pct": 3.0,          # 고점 대비 추적 정리 %
    "candidate_count": 6,      # 후보 수 · 최대 가상 포지션 수
    "market_scope": "ALL",     # ALL / KR / US
    "capital_krw": 10000000,   # 시작 자본금(원) — 기본 1,000만 원
    "order_mode": "equal",     # equal(자동 균등) | amount(1회 매수 금액) | pct(자본 대비 %)
    "order_amount_krw": 1000000,   # 1회 매수 금액(원) — order_mode='amount'
    "order_pct": 10.0,             # 1회 매수 비중(%) — order_mode='pct'
    "strategy_mode": "scalp_flow",  # scalp_flow(⚡ 단타 수급 우선) | balanced(기존 균형)
}
STRATEGY_MODES = ("scalp_flow", "balanced")

def norm_strategy_settings(st):
    """전략 모드 정규화 — scalp_flow(⚡ 단타 수급 우선 · 기본) / balanced(기존 균형)"""
    st["strategy_mode"] = st.get("strategy_mode") if st.get("strategy_mode") in STRATEGY_MODES else "scalp_flow"
    return st


def norm_money_settings(st):
    """금액 설정 정규화 — capital_krw(시작 자본금) · order_mode · order_amount_krw · order_pct · strategy_mode"""
    norm_strategy_settings(st)
    try:
        cap = float(st.get("capital_krw") or 0)
    except Exception:
        cap = 0
    st["capital_krw"] = int(min(1_000_000_000_000, round(cap))) if cap > 0 else 10_000_000
    if st.get("order_mode") not in ("equal", "amount", "pct"):
        st["order_mode"] = "equal"
    try:
        amt = float(st.get("order_amount_krw") or 0)
    except Exception:
        amt = 0
    st["order_amount_krw"] = int(min(1_000_000_000_000, round(amt))) if amt > 0 else 1_000_000
    try:
        op = float(st.get("order_pct") or 0)
    except Exception:
        op = 0
    st["order_pct"] = min(100.0, round(op, 2)) if op > 0 else 10.0
    return st

LEGAL = "점검용 · 투자 권유 아님 · 가상 모의 기록(실거래 0건 · 계좌 연동 없음)"

# ── 30일×24시간 무중단 용량 안전 상한 (repo ledger.json ≤ 300KB · localStorage 5MB 절대 초과 불가) ──
CAPS = {
    "EQUITY": 500,        # equity_curve 최대 500포인트 (자동 다운샘플링 · 첫/최근 유지)
    "TRADES": 300,        # trades 최근 300건 롤링 (누적 통계는 stats/daily_summary 에 100% 보존)
    "RUN_LOG": 100,       # run_log 최근 100줄 롤링
    "DAILY": 365,         # daily_summary 하루 1행 · 최대 365행 (초과분 monthly_summary 로 무손실 승격)
    "MONTHLY": 120,       # monthly_summary 월 1행 · 최대 120행(10년 ≈ 15KB)
    "CAP_HISTORY": 50,    # capital_history 최대 50건
}
BACKOFF_STEPS = [60, 120, 300, 900]   # 429/연속 오류 시 지수 백오프(초)
SIM_COUNT_OVERRIDE = None   # 단위 테스트용(용량 시뮬레이션) — 운영은 항상 10,000회


def ensure_stats(led):
    st = led.get("stats")
    if not isinstance(st, dict):
        st = {}
    cap = ledger_capital(led)
    d = {
        "total_runs": int(led.get("total_runs") or 0),
        "first_started_at": led.get("created_at"),
        "active_days": 0, "wins": 0, "losses": 0, "closed_trades": 0,
        "realized_pnl_krw": 0, "total_fees_krw": 0,
        "peak_equity_krw": cap, "max_drawdown_pct": 0.0, "archived_trade_count": 0,
    }
    for k, v in d.items():
        st.setdefault(k, v)
    if not isinstance(led.get("daily_summary"), list):
        ds = []
        for e in led.get("daily_equity") or []:
            eq = float(e.get("equityKrw") or 0)
            ds.append({"date": e.get("date"), "runs": int(e.get("runs") or 0), "trades": 0, "wins": 0, "losses": 0,
                       "open": eq, "close": eq, "high": eq, "low": eq, "pnl_krw": 0})
        led["daily_summary"] = ds
    if not isinstance(led.get("monthly_summary"), list):
        led["monthly_summary"] = []
    st["active_days"] = len(led.get("daily_summary") or [])
    led["stats"] = st
    return st


def compact_equity_curve(curve, max_points=None):
    max_points = int(max_points or CAPS["EQUITY"])
    if not curve or len(curve) <= max_points:
        return curve
    n = len(curve)
    last = n - 1
    out = []
    for i in range(max_points):
        idx = int(round(i * last / (max_points - 1)))
        out.append(curve[idx])
    return out


def promote_daily_to_monthly(led):
    """daily_summary 가 365행을 넘으면 가장 오래된 '달'을 monthly_summary(월 1행)로 무손실 승격."""
    ds = led.get("daily_summary") or []
    if len(ds) <= CAPS["DAILY"]:
        return ds
    ms = led.get("monthly_summary")
    if not isinstance(ms, list):
        ms = []
        led["monthly_summary"] = ms
    while len(ds) > CAPS["DAILY"]:
        first_month = str(ds[0].get("date") or "")[:7]
        i = 0
        while i < len(ds) and str(ds[i].get("date") or "")[:7] == first_month:
            i += 1
        if i == 0:
            i = 1
        rows = ds[:i]
        del ds[:i]
        agg = {
            "month": first_month,
            "open_equity": int(round(safe_float(rows[0].get("open"), 0.0) or 0.0)),
            "close_equity": int(round(safe_float(rows[-1].get("close"), 0.0) or 0.0)),
            "high": 0, "low": float("inf"),
            "runs": 0, "trades": 0, "wins": 0, "losses": 0, "realized_pnl_krw": 0,
        }
        for r in rows:
            agg["high"] = max(agg["high"], safe_float(r.get("high"), 0.0) or 0.0)
            agg["low"] = min(agg["low"], safe_float(r.get("low", r.get("open")), 0.0) or 0.0)
            agg["runs"] += int(r.get("runs") or 0)
            agg["trades"] += int(r.get("trades") or 0)
            agg["wins"] += int(r.get("wins") or 0)
            agg["losses"] += int(r.get("losses") or 0)
            agg["realized_pnl_krw"] += int(round(safe_float(r.get("pnl_krw"), 0.0) or 0.0))
        if not math.isfinite(agg["low"]):
            agg["low"] = agg["open_equity"]
        agg["low"] = int(round(agg["low"]))
        agg["high"] = int(round(agg["high"]))
        ex = None
        for m in ms:
            if m.get("month") == first_month:
                ex = m
                break
        if ex:
            ex["close_equity"] = agg["close_equity"]
            ex["high"] = max(float(ex.get("high") or 0), agg["high"])
            ex["low"] = min(float(ex.get("low") or agg["low"]), agg["low"])
            ex["runs"] = int(ex.get("runs") or 0) + agg["runs"]
            ex["trades"] = int(ex.get("trades") or 0) + agg["trades"]
            ex["wins"] = int(ex.get("wins") or 0) + agg["wins"]
            ex["losses"] = int(ex.get("losses") or 0) + agg["losses"]
            ex["realized_pnl_krw"] = int(ex.get("realized_pnl_krw") or 0) + agg["realized_pnl_krw"]
        else:
            ms.append(agg)
        if len(ms) > CAPS["MONTHLY"]:
            led["monthly_summary"] = ms[-CAPS["MONTHLY"]:]
            ms = led["monthly_summary"]
    led["daily_summary"] = ds
    return ds


def compact_ledger(led, caps=None):
    caps = caps or CAPS
    trades = led.get("trades") or []
    if len(trades) > caps["TRADES"]:
        drop = len(trades) - caps["TRADES"]
        led["trades"] = trades[drop:]
        st = ensure_stats(led)
        st["archived_trade_count"] = int(st.get("archived_trade_count") or 0) + drop
    led["equity_curve"] = compact_equity_curve(led.get("equity_curve") or [], caps["EQUITY"])
    led["run_log"] = (led.get("run_log") or [])[-caps["RUN_LOG"]:]
    ds = led.get("daily_summary") or []
    if len(ds) > caps["DAILY"]:
        promote_daily_to_monthly(led)
    ms = led.get("monthly_summary") or []
    if len(ms) > caps.get("MONTHLY", CAPS["MONTHLY"]):
        led["monthly_summary"] = ms[-caps.get("MONTHLY", CAPS["MONTHLY"]):]
    ch = led.get("capital_history") or []
    if len(ch) > caps["CAP_HISTORY"]:
        led["capital_history"] = ch[-caps["CAP_HISTORY"]:]
    st = ensure_stats(led)
    st["total_runs"] = int(led.get("total_runs") or 0)
    st["active_days"] = len(led.get("daily_summary") or [])
    return led


# ═══════════════════════════════════════════════════════════════════════════
# 유틸
# ═══════════════════════════════════════════════════════════════════════════
def now_kst() -> dt.datetime:
    return dt.datetime.now(KST)


def iso_now() -> str:
    return now_kst().replace(microsecond=0).isoformat()


def short_at(iso) -> str:
    """'YYYY-MM-DDTHH:MM' — 배열 항목용 짧은 시각(용량 절약)"""
    return str(iso or "")[:16]


def nshort(v):
    """정수면 int, 아니면 소수 2자리 — JSON 용량 절약('123.0' → '123')"""
    try:
        f = float(v)
    except Exception:
        return v
    if abs(f - round(f)) < 1e-9:
        return int(round(f))
    return round(f, 2)


def cap(a: float, lo: float, hi: float) -> float:
    return lo if a < lo else hi if a > hi else a


def r2(v):
    return None if v is None else round(float(v), 2)


def r4(v):
    return None if v is None else round(float(v), 4)


def safe_float(v, default=None):
    try:
        if v is None:
            return default
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except Exception:
        return default


class NetError(RuntimeError):
    """HTTP 실패 — status(특히 429) 를 보존해 지수 백오프 판단에 쓴다."""
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


FETCH_SPACING_S = 0.28        # 전역 요청 간격(초/요청) — 100+ 동적 + 지수 포함 약 130요청 ≈ 40~60초
FETCH_MAX_WORKERS = 4         # 동시 워커(간격 제한과 함께 429 방어)
FETCH_MAX_429_BEFORE_STOP = 8 # 이번 실행에서 429 가 이만큼 나오면 재시도 중단 → 직전 스냅샷 폴백


class RateGate:
    """전역 요청 간격 제한 + 429/5xx 적응형 지수 백오프 (모든 워커 공유 · 0원 방어)"""
    def __init__(self, spacing=FETCH_SPACING_S):
        self.lock = threading.Lock()
        self.base_spacing = float(spacing)
        self.spacing = float(spacing)
        self.next_at = 0.0
        self.pause_until = 0.0
        self.hits_429 = 0
        self.hits_5xx = 0
        self.timeouts = 0
        self.requests = 0
        self.retries = 0
        self._start = time.time()

    def wait(self):
        with self.lock:
            now = time.time()
            t = max(now, self.next_at, self.pause_until)
            self.next_at = t + self.spacing
            self.requests += 1
        delay = t - time.time()
        if delay > 0:
            time.sleep(delay)

    def on_throttle(self, status, attempt):
        with self.lock:
            if status == 429:
                self.hits_429 += 1
                self.spacing = min(1.5, max(self.spacing * 1.5, 0.45))   # 429 → 간격 확대
                cool = min(8.0, 1.5 * (2 ** attempt)) + random.random() * 0.4
                self.pause_until = max(self.pause_until, time.time() + cool)
            else:
                self.hits_5xx += 1
                self.spacing = min(1.0, self.spacing * 1.15)
                cool = min(4.0, 0.7 * (2 ** attempt)) + random.random() * 0.25
                self.pause_until = max(self.pause_until, time.time() + cool)
            return cool

    def elapsed(self):
        return round(time.time() - self._start, 1)

    def stats(self):
        return {
            "requests": self.requests, "retries": self.retries,
            "hits_429": self.hits_429, "hits_5xx": self.hits_5xx, "timeouts": self.timeouts,
            "elapsed_sec": self.elapsed(), "spacing_s": round(self.base_spacing, 2),
        }


def http_get_json(url: str, timeout: int = 20, retries: int = 2, gate=None, headers=None):
    """JSON GET — RateGate 간격 제한 + 429/5xx 지수 백오프 1~2회 재시도 (429 폭주 시 즉시 중단)"""
    last = None
    last_status = None
    for attempt in range(retries + 1):
        if gate is not None:
            gate.wait()
        try:
            hdrs = {
                "User-Agent": UA,
                "Accept": "application/json,text/plain,*/*",
                "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
            }
            if headers:
                hdrs.update(headers)
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
        except Exception as e:  # noqa: BLE001
            last = e
            code = getattr(e, "code", None)
            last_status = int(code) if code is not None else None
            retryable = last_status in (429, 500, 502, 503, 504) or last_status is None
            if not retryable or attempt >= retries:
                break
            if gate is not None and last_status == 429 and gate.hits_429 >= FETCH_MAX_429_BEFORE_STOP:
                break        # 429 폭주 — 재시도 중단하고 직전 스냅샷 폴백에 맡긴다
            if gate is not None:
                gate.retries += 1
                if last_status == 429:
                    gate.on_throttle(429, attempt)
                elif last_status is None:
                    with gate.lock:
                        gate.timeouts += 1
                        cool = 0.6 * (attempt + 1) + random.random() * 0.2
                        gate.pause_until = max(gate.pause_until, time.time() + cool)
                else:
                    gate.on_throttle(last_status, attempt)
            else:
                time.sleep(min(4.0, 1.0 * (2 ** attempt)) + random.random() * 0.2)
    raise NetError("HTTP 실패: %s (%s)" % (url, last), status=last_status)


def note_net_failure(led, status=None, msg=None):
    ns = led.setdefault("net_state", {})
    ns["consecutive_errors"] = int(ns.get("consecutive_errors") or 0) + 1
    idx = min(ns["consecutive_errors"] - 1, len(BACKOFF_STEPS) - 1)
    secs = BACKOFF_STEPS[idx]
    ns["backoff_seconds"] = secs
    ns["backoff_until"] = (now_kst() + dt.timedelta(seconds=secs)).replace(microsecond=0).isoformat()
    if status == 429:
        ns["last_429_at"] = iso_now()
    ns["last_error"] = "%s %s" % (status or "", (msg or "")[:120])
    return ns


def note_net_success(led):
    ns = led.setdefault("net_state", {})
    ns["consecutive_errors"] = 0
    ns["backoff_until"] = None
    ns["backoff_seconds"] = 0
    ns["last_ok_at"] = iso_now()
    ns["last_error"] = None
    return ns


def backoff_remain_sec(led):
    ns = led.get("net_state") or {}
    bu = ns.get("backoff_until")
    if not bu:
        return 0
    try:
        t = dt.datetime.fromisoformat(str(bu))
        if t.tzinfo is None:
            t = t.replace(tzinfo=KST)
        remain = (t - now_kst()).total_seconds()
        return int(remain) if remain > 0 else 0
    except Exception:
        return 0


# ═══════════════════════════════════════════════════════════════════════════
# 시세 (Yahoo Finance 공개 chart API · API 키 0 · 무료)
# ═══════════════════════════════════════════════════════════════════════════
def fetch_chart(symbol: str, gate=None):
    """Yahoo chart API 단일 심볼 조회 → {price, changePct, closes[], volumes[], currency, name}"""
    q = urllib.parse.quote(symbol, safe="")
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s"
           "?range=3mo&interval=1d&includePrePost=false" % q)
    j = http_get_json(url, gate=gate)
    res = ((j or {}).get("chart") or {}).get("result") or []
    if not res:
        raise RuntimeError("빈 차트 응답: %s" % symbol)
    r = res[0]
    meta = r.get("meta") or {}
    qd = (((r.get("indicators") or {}).get("quote") or [{}])[0]) or {}
    closes_raw = qd.get("close") or []
    vols_raw = qd.get("volume") or []
    highs_raw = qd.get("high") or []
    lows_raw = qd.get("low") or []
    closes, volumes, highs, lows = [], [], [], []
    for i, c in enumerate(closes_raw):
        cf = safe_float(c)
        if cf is None:
            continue
        closes.append(float(cf))
        volumes.append(float(safe_float(vols_raw[i] if i < len(vols_raw) else None, 0.0) or 0.0))
        highs.append(safe_float(highs_raw[i] if i < len(highs_raw) else None, cf))
        lows.append(safe_float(lows_raw[i] if i < len(lows_raw) else None, cf))
    if not closes:
        raise RuntimeError("종가 배열 없음: %s" % symbol)
    price = safe_float(meta.get("regularMarketPrice"), closes[-1])
    chg = safe_float(meta.get("regularMarketChangePercent"))
    if chg is None:
        prev = closes[-2] if len(closes) >= 2 else closes[-1]
        chg = (price - prev) / prev * 100.0 if prev else 0.0
    n = SNAPSHOT_BARS
    return {
        "symbol": symbol,
        "price": float(price),
        "changePct": float(chg),
        "closes": closes[-n:],
        "volumes": volumes[-n:],
        "highs": highs[-n:],
        "lows": lows[-n:],
        "currency": meta.get("currency") or "",
        "name": meta.get("longName") or meta.get("shortName") or symbol,
    }


def fetch_fx_usdkrw(last_known=None, gate=None):
    """USD/KRW — Yahoo KRW=X 우선, 실패 시 frankfurter.dev(무료·키 없음) → 마지막 값 → 1400"""
    try:
        c = fetch_chart("KRW=X", gate=gate)
        if c and c["price"] and 500 < c["price"] < 5000:
            return round(float(c["price"]), 2), "yahoo"
    except Exception:
        pass
    try:
        j = http_get_json("https://api.frankfurter.dev/v1/latest?base=USD&symbols=KRW", timeout=15, gate=gate)
        v = safe_float(((j or {}).get("rates") or {}).get("KRW"))
        if v:
            return round(float(v), 2), "frankfurter"
    except Exception:
        pass
    if last_known:
        return float(last_known), "ledger-last"
    return 1400.0, "fallback-default"


# ═══════════════════════════════════════════════════════════════════════════
# 동적 수급 TOP 자동 편입 (0원 공개 순위 · 매 회차 · 실패 시 코어 100 자동 폴백)
#   · KR: stock.naver.com 공개 순위 API (거래대금 · 거래량 · 상승률 × KOSPI/KOSDAQ)
#   · US: Yahoo Finance 공개 screener (most_actives · day_gainers)
#   · 코어 100 불변 · 보유 포지션 절대 탈락 0 · 총합 ≤ 120종목
# ═══════════════════════════════════════════════════════════════════════════
def _kr_norm_item(it, mkt):
    krx = it.get("krx") or {}
    code = str(it.get("itemCode") or "").strip()
    if not code:
        return None
    return {
        "code": code, "name": str(it.get("itemName") or code).strip(),
        "market": "KR", "kind": mkt,
        "price": safe_float(krx.get("currentPrice"), 0.0) or 0.0,
        "changePct": safe_float(krx.get("changeRate"), 0.0) or 0.0,
        "volume": safe_float(krx.get("tradingVolume"), 0.0) or 0.0,
        "value": safe_float(krx.get("tradingValue"), 0.0) or 0.0,
        "tradable": (str(krx.get("tradableStatus") or "tradable") == "tradable" and
                     str(krx.get("tradableStatusCode") or "ok") == "ok"),
    }


def kr_flow_eligible(it):
    """동적 KR 편입 필터 — 우선주·스팩·리츠·ETF/ETN·동전주·저유동성·관리/거래정지 제외"""
    code, name = it["code"], it["name"]
    up = name.upper()
    if not it.get("tradable"):
        return False
    if len(code) == 6 and code[-1] in "579KL":           # 우선주 (끝자리 5·7·9·K·L)
        return False
    if "스팩" in name or "리츠" in name:                  # SPAC · 리츠
        return False
    if any(up.startswith(p) for p in KR_ETF_NAME_PREFIXES):
        return False
    if any(w in name for w in KR_ETF_NAME_WORDS):          # 레버리지·인버스·선물·ETN 등
        return False
    if it["price"] < KR_MIN_PRICE:                         # 동전주
        return False
    if it["value"] < KR_MIN_TRADING_VALUE:                 # 저유동성 (거래대금 50억 미만)
        return False
    if it["volume"] < KR_MIN_VOLUME:
        return False
    return True


def _us_norm_item(q):
    sym = str(q.get("symbol") or "").upper().strip()
    return {
        "code": sym, "symbol": sym,
        "name": str(q.get("shortName") or q.get("longName") or sym).strip(),
        "market": "US", "kind": "NASDAQ" if str(q.get("exchange") or "") in ("NMS", "NGM", "NCM") else "NYSE",
        "price": safe_float(q.get("regularMarketPrice"), 0.0) or 0.0,
        "changePct": safe_float(q.get("regularMarketChangePercent"), 0.0) or 0.0,
        "volume": safe_float(q.get("regularMarketVolume"), 0.0) or 0.0,
        "value": (safe_float(q.get("regularMarketVolume"), 0.0) or 0.0) * (safe_float(q.get("regularMarketPrice"), 0.0) or 0.0),
        "mcap": safe_float(q.get("marketCap"), 0.0) or 0.0,
        "quoteType": str(q.get("quoteType") or ""),
        "exchange": str(q.get("exchange") or ""),
    }


def us_flow_eligible(it):
    """동적 US 편입 필터 — EQUITY·정규 상장(Nasdaq/NYSE)·$3 이상·거래량 100만+·시총 $1B+·워런트/우선주 제외"""
    sym, nm = it["symbol"], it["name"].lower()
    if not sym or len(sym) > 6:
        return False
    if any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ-" for c in sym):
        return False
    if it.get("quoteType") != "EQUITY":
        return False
    if it.get("exchange") not in US_EXCHANGES:
        return False
    if it["price"] < US_MIN_PRICE:
        return False
    if it["volume"] < US_MIN_VOLUME:
        return False
    if it["mcap"] and it["mcap"] < US_MIN_MCAP:
        return False
    if "warrant" in nm or "preferred" in nm or " rights" in nm:
        return False
    return True


def _pick_from_lanes(lanes, quotas, slots, extra, is_excluded):
    """레인(정렬된 후보 리스트)에서 quota 만큼 편입 → 남은 슬롯 → 예비 후보(실패 대비)까지."""
    picked = []
    used = set()

    def take(lane, n):
        tag, items, _metric = lane
        got = 0
        for rank, it in enumerate(items, 1):
            if got >= n:
                break
            key = it["key"]
            if key in used or is_excluded(it):
                continue
            used.add(key)
            picked.append(it["out"](tag, rank))
            got += 1

    for lane, qn in zip(lanes, quotas):
        if qn > 0:
            take(lane, qn)
    # 남은 슬롯 → 예비 후보(+EXTRA) 까지 레인 순서대로
    target = slots + extra
    guard = 0
    while len(picked) < target and guard < 60:
        guard += 1
        before = len(picked)
        for lane in lanes:
            if len(picked) >= target:
                break
            take(lane, 1)
        if len(picked) == before:
            break
    return picked


def select_dynamic_flow(exclude_codes, exclude_syms, kr_slots, us_slots, gate):
    """동적 수급 TOP 후보 선정 → {"kr": [...], "us": [...], "sources_status": {...}, "source_notes": {...}}"""
    out = {"kr": [], "us": [], "sources_status": {"kr": "fallback", "us": "fallback"}, "source_notes": {}}

    # ── KR: 네이버 금융 공개 순위 (거래대금 · 거래량 · 상승률 × KOSPI/KOSDAQ = 6요청) ──
    req = ok = 0
    errs = []
    raw = {"tradingValueDesc": [], "tradingVolumeDesc": [], "changeRateDescUpAll": []}
    for key in NAVER_RANK_KEYS:
        for mkt in ("KOSPI", "KOSDAQ"):
            req += 1
            try:
                j = http_get_json(NAVER_RANK_URL % (key, mkt), timeout=12, retries=1, gate=gate,
                                  headers={"Referer": "https://stock.naver.com/"})
                for it in (j or {}).get("items") or []:
                    n = _kr_norm_item(it, mkt)
                    if n:
                        raw[key].append(n)
                ok += 1
            except Exception as e:  # noqa: BLE001
                errs.append("%s/%s: %s" % (key, mkt, str(e)[:70]))
    out["sources_status"]["kr"] = "ok" if (req and ok == req) else ("partial" if ok > 0 else "fallback")
    out["source_notes"]["kr"] = {"requests": "%d/%d" % (ok, req), "errors": errs[:3]}
    if kr_slots > 0 and ok > 0:
        metric = {"tradingValueDesc": ("value", "거래대금"), "tradingVolumeDesc": ("volume", "거래량"),
                  "changeRateDescUpAll": ("changePct", "상승률")}
        lanes = []
        for key in NAVER_RANK_KEYS:
            mk, tag = metric[key]
            items = sorted(raw[key], key=lambda x: x.get(mk) or 0.0, reverse=True)
            norm = []
            for it in items:
                if not kr_flow_eligible(it):
                    continue
                norm.append({
                    "key": it["code"],
                    "it": it,
                    "out": (lambda tag_, rank_, _it=it: {
                        "symbol": _it["code"] + (".KS" if _it["kind"] == "KOSPI" else ".KQ"),
                        "code": _it["code"], "name": _it["name"], "market": "KR", "kind": _it["kind"],
                        "source": "dynamic_kr", "flow_tag": tag_, "flow_rank": rank_,
                    }),
                })
            lanes.append((tag, norm, mk))
        quotas = [min(kr_slots, 4), min(max(0, kr_slots - 4), 3), 0]
        quotas[2] = max(0, kr_slots - quotas[0] - quotas[1])
        out["kr"] = _pick_from_lanes(lanes, quotas, kr_slots, DYNAMIC_EXTRA_CANDIDATES,
                                     lambda x: (x["key"] in exclude_codes))

    # ── US: Yahoo Finance 공개 screener (most_actives · day_gainers = 2요청) ──
    req2 = ok2 = 0
    errs2 = []
    lanes2 = []
    for scr, tag in YAHOO_SCREENER_IDS:
        req2 += 1
        try:
            j = http_get_json(YAHOO_SCREENER_URL % scr, timeout=12, retries=1, gate=gate)
            qs = ((((j or {}).get("finance") or {}).get("result") or [{}])[0] or {}).get("quotes") or []
            items = [_us_norm_item(q) for q in qs]
            items = [x for x in items if x["symbol"]]
            ok2 += 1
            if tag == "거래량":
                items.sort(key=lambda x: x.get("volume") or 0.0, reverse=True)
            else:
                items.sort(key=lambda x: x.get("changePct") or 0.0, reverse=True)
            norm = []
            for it in items:
                if not us_flow_eligible(it):
                    continue
                norm.append({
                    "key": it["symbol"],
                    "it": it,
                    "out": (lambda tag_, rank_, _it=it: {
                        "symbol": _it["symbol"], "code": _it["symbol"], "name": _it["name"],
                        "market": "US", "kind": _it["kind"],
                        "source": "dynamic_us", "flow_tag": tag_, "flow_rank": rank_,
                    }),
                })
            lanes2.append((tag, norm, "volume" if tag == "거래량" else "changePct"))
        except Exception as e:  # noqa: BLE001
            errs2.append("%s: %s" % (scr, str(e)[:70]))
    out["sources_status"]["us"] = "ok" if (req2 and ok2 == req2) else ("partial" if ok2 > 0 else "fallback")
    out["source_notes"]["us"] = {"requests": "%d/%d" % (ok2, req2), "errors": errs2[:3]}
    if us_slots > 0 and ok2 > 0:
        quotas2 = [min(us_slots, 6), max(0, us_slots - min(us_slots, 6))]
        out["us"] = _pick_from_lanes(lanes2, quotas2, us_slots, DYNAMIC_EXTRA_CANDIDATES,
                                     lambda x: (x["key"] in exclude_syms))
    return out


def collect_held_extra(led):
    """보유 가상 포지션 중 코어 100 밖 종목 — 절대 탈락 금지(추적·청산 연속성) 위해 추가 조회"""
    core = {u[0] for u in UNIVERSE}
    out = []
    seen = set()
    for p in led.get("positions") or []:
        ys = p.get("ySymbol") or p.get("symbol")
        if not ys or ys in core or ys in seen:
            continue
        seen.add(ys)
        out.append({
            "symbol": ys, "code": str(p.get("code") or ys.split(".")[0]),
            "name": p.get("name") or ys,
            "market": p.get("market") or ("KR" if ys.endswith((".KS", ".KQ")) else "US"),
            "kind": "HELD",
        })
    return out


def fetch_market(plan=None, held_extra=None, old_snap=None, gate=None):
    """코어 100 + 동적 수급(KR/US) + 보유 추가 + 지수 + 환율 조회 → (snapshot, errors)
       · 실패 종목은 직전 스냅샷(old_snap) 값으로 폴백(fallback=True, 가격 변동 없음 정직 표기)
       · 동적 소스 실패 시 해당 시장 동적 슬롯만 건너뛰고 코어 100 으로 정상 실행"""
    gate = gate or RateGate(FETCH_SPACING_S)
    plan = plan or {}
    held_extra = held_extra or []
    old_snap = old_snap or {}
    kr_slots = int(plan.get("kr_slots", DYNAMIC_KR_MAX) or 0)
    us_slots = int(plan.get("us_slots", DYNAMIC_US_MAX) or 0)
    dyn_kr_plan = list(plan.get("kr") or [])
    dyn_us_plan = list(plan.get("us") or [])
    core_syms = {u[0] for u in UNIVERSE}

    errors = []
    tasks = []
    for u in UNIVERSE:
        tasks.append(("core", u[0], u[1], u[2], u[3], u[4], None, None))
    for d in dyn_kr_plan:
        if d["symbol"] not in core_syms:
            tasks.append(("dyn_kr", d["symbol"], d["code"], d["name"], "KR", d.get("kind") or "KOSPI", d.get("flow_tag"), d.get("flow_rank")))
    for d in dyn_us_plan:
        if d["symbol"] not in core_syms:
            tasks.append(("dyn_us", d["symbol"], d["code"], d["name"], "US", d.get("kind") or "NASDAQ", d.get("flow_tag"), d.get("flow_rank")))
    for h in held_extra:
        if h["symbol"] not in core_syms:
            tasks.append(("held", h["symbol"], h["code"], h["name"], h["market"], h.get("kind") or "HELD", None, None))
    for i in INDICES:
        tasks.append(("index", i[0], i[0], i[1], i[2], "INDEX", None, None))

    fetched = {}

    def job(t):
        kind, ysym = t[0], t[1]
        try:
            c = fetch_chart(ysym, gate=gate)
            return (kind, ysym, c, None)
        except Exception as e:  # noqa: BLE001
            return (kind, ysym, None, str(e))

    with ThreadPoolExecutor(max_workers=FETCH_MAX_WORKERS) as ex:
        futs = [ex.submit(job, t) for t in tasks]
        for f in as_completed(futs):
            kind, ysym, c, err = f.result()
            if err:
                errors.append("%s: %s" % (ysym, err))
            else:
                fetched[(kind, ysym)] = c

    old_by_sym = {}
    for q in (old_snap.get("quotes") or []):
        if isinstance(q, dict) and q.get("symbol"):
            old_by_sym[q["symbol"]] = q
    old_idx = old_snap.get("indices") or {}

    def quote_of(kind, ysym, code, name, market, knd, source, flow_tag=None, flow_rank=None):
        c = fetched.get((kind, ysym))
        if c is not None:
            q = {
                "symbol": ysym, "code": code, "name": name,
                "market": market, "kind": knd,
                "currency": c["currency"] or ("KRW" if market == "KR" else "USD"),
                "price": r4(c["price"]), "changePct": r4(c["changePct"]),
                "closes": [r4(x) for x in c["closes"]],
                "volumes": [round(float(x), 0) for x in c["volumes"]],
                "source": source,
            }
        elif ysym in old_by_sym:
            q = copy.deepcopy(old_by_sym[ysym])
            q["source"] = source
            q["fallback"] = True
        else:
            return None
        if flow_tag is not None:
            q["flow_tag"] = flow_tag
            q["flow_rank"] = flow_rank
        return q

    quotes = []
    indices = {}
    backfilled = []

    # 1) 코어 100 (실패 시 직전 스냅샷 폴백)
    for u in UNIVERSE:
        q = quote_of("core", u[0], u[1], u[2], u[3], u[4], "core")
        if q:
            if q.get("fallback"):
                backfilled.append(u[0])
            quotes.append(q)

    # 2) 동적 수급 KR/US — 성공(또는 직전 스냅샷 보유) 순서대로 슬롯 상한까지
    dyn_meta = []
    kr_added = 0
    for d in dyn_kr_plan:
        if kr_added >= kr_slots or len(quotes) >= TOTAL_SCAN_CAP:
            break
        if d["symbol"] in core_syms:
            continue
        q = quote_of("dyn_kr", d["symbol"], d["code"], d["name"], "KR", d.get("kind") or "KOSPI",
                     "dynamic_kr", d.get("flow_tag"), d.get("flow_rank"))
        if not q:
            continue
        if q.get("fallback"):
            backfilled.append(d["symbol"])
        quotes.append(q)
        kr_added += 1
        dyn_meta.append({"symbol": d["symbol"], "code": d["code"], "name": d["name"], "market": "KR",
                         "source": "dynamic_kr", "flow_tag": d.get("flow_tag"), "flow_rank": d.get("flow_rank"),
                         "fallback": bool(q.get("fallback"))})
    us_added = 0
    for d in dyn_us_plan:
        if us_added >= us_slots or len(quotes) >= TOTAL_SCAN_CAP:
            break
        if d["symbol"] in core_syms:
            continue
        q = quote_of("dyn_us", d["symbol"], d["code"], d["name"], "US", d.get("kind") or "NASDAQ",
                     "dynamic_us", d.get("flow_tag"), d.get("flow_rank"))
        if not q:
            continue
        if q.get("fallback"):
            backfilled.append(d["symbol"])
        quotes.append(q)
        us_added += 1
        dyn_meta.append({"symbol": d["symbol"], "code": d["code"], "name": d["name"], "market": "US",
                         "source": "dynamic_us", "flow_tag": d.get("flow_tag"), "flow_rank": d.get("flow_rank"),
                         "fallback": bool(q.get("fallback"))})

    # 3) 보유 추가(코어·동적에 이미 포함된 심볼은 제외) — 절대 탈락 금지
    have = {q["symbol"] for q in quotes}
    for h in held_extra:
        if h["symbol"] in have:
            continue
        q = quote_of("held", h["symbol"], h["code"], h["name"], h["market"], h.get("kind") or "HELD", "held")
        if q:
            if q.get("fallback"):
                backfilled.append(h["symbol"])
            quotes.append(q)
            have.add(h["symbol"])

    # 4) 지수
    for i in INDICES:
        kind, ysym, code, name, market = "index", i[0], i[0], i[1], i[2]
        c = fetched.get((kind, ysym))
        if c is not None:
            indices[code] = {
                "ySymbol": ysym, "name": name, "market": market,
                "price": r4(c["price"]), "changePct": r4(c["changePct"]),
                "closes": [r4(x) for x in c["closes"]],
            }
        elif isinstance(old_idx.get(code), dict):
            indices[code] = copy.deepcopy(old_idx[code])

    fx, fx_src = fetch_fx_usdkrw(last_known=old_snap.get("fx_usdkrw"), gate=gate)

    status = plan.get("sources_status") or {"kr": "fallback", "us": "fallback"}
    notes = plan.get("source_notes") or {}
    dynamic_summary = {
        "base_count": len(UNIVERSE),
        "base_kr": sum(1 for u in UNIVERSE if u[3] == "KR"),
        "base_us": sum(1 for u in UNIVERSE if u[3] == "US"),
        "dynamic_kr": kr_added, "dynamic_us": us_added,
        "dynamic_symbols": dyn_meta,
        "sources_status": status,
        "source_notes": notes,
        "updated_at": iso_now(),
        "note": "무료 공개 순위(네이버 금융 · Yahoo Finance) 기준 준실시간 · Actions 30분 주기 · 투자 권유 아님",
    }

    snap = {
        "schema": SCHEMA_SNAPSHOT,
        "at": iso_now(),
        "data_freshness": "LIVE" if quotes else "STALE",
        "fx_usdkrw": fx,
        "fx_source": fx_src,
        "indices": indices,
        "quotes": quotes,
        "dynamic_summary": dynamic_summary,
        "errors": errors[:20],
        "fallback_symbols": backfilled[:30],
        "fetch_stats": gate.stats(),
        "source": "Yahoo Finance 공개 chart API · 네이버 금융 공개 순위 · API 키 0원 · 무료",
        "note": "공개 시세 기준 · 지연/장외 가능 · 점검용(투자 권유 아님)",
    }
    return snap, errors


# ═══════════════════════════════════════════════════════════════════════════
# 지표 계산 (JS 홈피 엔진과 동일한 공식)
# ═══════════════════════════════════════════════════════════════════════════
def sma(arr, n):
    if len(arr) < n or n <= 0:
        return None
    return sum(arr[-n:]) / n


def rsi(closes, n=14):
    if len(closes) < n + 1:
        return None
    gains, losses = 0.0, 0.0
    for i in range(-n, 0):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    ag, al = gains / n, losses / n
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    rs = ag / al
    return 100.0 - (100.0 / (1.0 + rs))


def daily_returns(closes, n=60):
    arr = closes[-n:] if len(closes) > n else closes
    out = []
    for i in range(1, len(arr)):
        if arr[i - 1]:
            r = arr[i] / arr[i - 1] - 1.0
            if -0.5 < r < 0.5:
                out.append(r)
    return out


def stdev(xs):
    if len(xs) < 2:
        return 0.0
    m = sum(xs) / len(xs)
    v = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    return math.sqrt(v)


def indicators(q):
    closes = [float(x) for x in (q.get("closes") or []) if x is not None]
    vols = [float(x) for x in (q.get("volumes") or []) if x is not None]
    price = float(q.get("price") or (closes[-1] if closes else 0.0))
    s5, s20, s60 = sma(closes, 5), sma(closes, 20), sma(closes, 60)
    # 마지막 봉이 오늘(진행 중) 봉이면 직전 확정 종가 기준으로도 SMA 를 본다
    c_prev = closes[:-1] if len(closes) >= 2 else closes
    s20p = sma(c_prev, 20) or s20
    s60p = sma(c_prev, 60) or s60
    chg = safe_float(q.get("changePct"))
    if chg is None:
        prev = closes[-2] if len(closes) >= 2 else price
        chg = (price - prev) / prev * 100.0 if prev else 0.0
    ret5 = (price / closes[-6] - 1.0) * 100.0 if len(closes) >= 6 else chg
    ret20 = (price / closes[-21] - 1.0) * 100.0 if len(closes) >= 21 else ret5
    hi20 = max(closes[-20:]) if len(closes) >= 2 else price
    lo20 = min(closes[-20:]) if len(closes) >= 2 else price
    vols20 = vols[-20:] if vols else []
    avg_vol = (sum(vols20) / len(vols20)) if vols20 else 0.0
    vol_ratio = (vols[-1] / avg_vol) if (vols and avg_vol > 0) else 1.0
    rets = daily_returns(closes, 60)
    vol_pct = stdev(rets) * 100.0 * math.sqrt(252.0)  # 연환산 변동성 %
    return {
        "price": price,
        "sma5": s5, "sma20": s20, "sma60": s60, "sma20_prev": s20p, "sma60_prev": s60p,
        "rsi14": rsi(closes, 14),
        "changePct": chg, "ret5": ret5, "ret20": ret20,
        "high20": hi20, "low20": lo20,
        "vol_ratio": vol_ratio,
        "vol_pct": vol_pct,
        "vol_of_day": stdev(rets[-20:]) * 100.0 if len(rets) >= 2 else 1.0,
        "overheated": bool(chg >= 12.0 or (rsi(closes, 14) or 50) >= 78.0 or (s20 and price > s20 * 1.25)),
    }


# ═══════════════════════════════════════════════════════════════════════════
# 타임머신 — 과거 일간 수익률 부트스트랩 몬테카를로 10,000회
# ═══════════════════════════════════════════════════════════════════════════
def timemachine(closes, price, upper_pct, lower_pct, horizon=10, n_sims=10000, seed=1):
    rets = daily_returns(closes, 60)
    if len(rets) < 10 or not price:
        return {"ok": False, "nSims": 0, "horizonDays": horizon,
                "probTargetPct": None, "probLowerPct": None, "probNeitherPct": None}
    up_px = price * (1.0 + upper_pct / 100.0)
    lo_px = price * (1.0 + lower_pct / 100.0)
    rng = random.Random(seed)
    n = len(rets)
    hit_up = hit_lo = 0
    for _ in range(n_sims):
        p = price
        done = False
        for _d in range(horizon):
            p *= (1.0 + rets[rng.randrange(n)])
            if p >= up_px:
                hit_up += 1
                done = True
                break
            if p <= lo_px:
                hit_lo += 1
                done = True
                break
        if done:
            continue
    neither = n_sims - hit_up - hit_lo
    return {
        "ok": True, "nSims": n_sims, "horizonDays": horizon,
        "probTargetPct": round(hit_up / n_sims * 100.0, 2),
        "probLowerPct": round(hit_lo / n_sims * 100.0, 2),
        "probNeitherPct": round(neither / n_sims * 100.0, 2),
        "sampleReturns": n,
    }


# ═══════════════════════════════════════════════════════════════════════════
# 7역할 판정 — MACRO · CHART · FLOW · TIMEMACHINE · RISK · EXECUTOR · AUDITOR
#   상태는 빨강(red)·파랑(blue)·회색(gray) 세 가지 + 수치만 쓴다 (투자권유 문구 0건)
# ═══════════════════════════════════════════════════════════════════════════
ROLE_META = [
    ("MACRO", "시장·거시 스캐너"),
    ("CHART", "차트·추세 분석가"),
    ("FLOW", "수급·변동성 체크"),
    ("TIMEMACHINE", "10,000회 타임머신 확률 검증기"),
    ("RISK", "리스크·하단 한도 감시자"),
    ("EXECUTOR", "모의 포지션 집행기"),
    ("AUDITOR", "성과·승률 복기 감사관"),
]


def state_of(score, lo=-12.0, hi=12.0):
    if score >= hi:
        return "red"
    if score <= lo:
        return "blue"
    return "gray"


def color_label(state):
    return "빨강" if state == "red" else ("파랑" if state == "blue" else "중립")


def make_role(rid, state, score, headline, note=None):
    full = dict(ROLE_META)[rid]
    return {
        "id": rid, "full": full,
        "state": state, "colorLabel": color_label(state),
        "score": round(float(score), 1),
        "headline": headline,
        "note": note or (color_label(state) + " · " + ("%.1f" % score)),
    }


def idx_score(idx, closes_name="closes"):
    """지수 하나 → 점수 (-100..100)"""
    if not idx:
        return 0.0, "지수 데이터 없음"
    closes = [float(x) for x in (idx.get("closes") or []) if x is not None]
    price = float(idx.get("price") or (closes[-1] if closes else 0.0))
    if not closes or not price:
        return 0.0, "지수 데이터 없음"
    s20 = sma(closes, 20)
    s60 = sma(closes, 60)
    chg = safe_float(idx.get("changePct"), 0.0) or 0.0
    sc = 0.0
    if s20:
        sc += 30.0 if price >= s20 else -30.0
    if s20 and s60:
        sc += 20.0 if s20 >= s60 else -20.0
    sc += cap(chg * 8.0, -25.0, 25.0)
    if len(closes) >= 6:
        r5 = (price / closes[-6] - 1.0) * 100.0
        sc += cap(r5 * 3.0, -20.0, 20.0)
    sc = cap(sc, -100.0, 100.0)
    trend = "20일선 위" if (s20 and price >= s20) else "20일선 아래"
    return sc, "%s %s · 일 %+.2f%%" % (idx.get("name", "지수"), trend, chg)


def role_macro(cand, snapshot, market):
    idxs = snapshot.get("indices") or {}
    if market == "KR":
        parts = [idxs.get("^KS11"), idxs.get("^KQ11")]
    else:
        parts = [idxs.get("^GSPC"), idxs.get("^IXIC")]
    scores, texts = [], []
    for p in parts:
        if p:
            s, t = idx_score(p)
            scores.append(s)
            texts.append(t)
    if not scores:
        return make_role("MACRO", "gray", 0, "시장 지수 데이터 없음", "중립 · 0.0")
    sc = sum(scores) / len(scores)
    st = state_of(sc)
    return make_role("MACRO", st, sc, " · ".join(texts[:2]))


def role_chart(ind):
    price, s20, s60 = ind["price"], ind["sma20"], ind["sma60"]
    sc = 0.0
    if s20:
        sc += 30.0 if price >= s20 else -30.0
    if s20 and s60:
        sc += 25.0 if s20 >= s60 else -25.0
    sc += cap(ind["ret5"] * 2.5, -25.0, 25.0)
    sc += cap(ind["ret20"] * 1.5, -20.0, 20.0)
    rsi_v = ind["rsi14"]
    if rsi_v is not None:
        if rsi_v >= 78:
            sc -= 15.0
        elif rsi_v <= 30:
            sc += 10.0
    sc = cap(sc, -100.0, 100.0)
    st = state_of(sc)
    hl = "5일 %+.2f%% · 20일 %+.2f%% · RSI %s · 20일선 %s" % (
        ind["ret5"], ind["ret20"],
        ("%.1f" % rsi_v) if rsi_v is not None else "–",
        "위" if (s20 and price >= s20) else "아래")
    return make_role("CHART", st, sc, hl)


def role_flow(ind):
    sc = 0.0
    vr = ind["vol_ratio"]
    sc += cap((vr - 1.0) * 40.0, -30.0, 30.0) * (1.0 if ind["changePct"] >= 0 else -1.0)
    sc += cap(ind["changePct"] * 4.0, -25.0, 25.0)
    sc -= cap(ind["vol_of_day"] - 2.0, 0.0, 20.0) * 1.0
    sc += 10.0 if ind["price"] >= ind["high20"] * 0.97 else (-10.0 if ind["price"] <= ind["low20"] * 1.03 else 0.0)
    sc = cap(sc, -100.0, 100.0)
    st = state_of(sc)
    hl = "거래량 배수 %.2f · 일변동성 %.2f%% · 하루 %+.2f%%" % (vr, ind["vol_of_day"], ind["changePct"])
    return make_role("FLOW", st, sc, hl)


def role_timemachine(tm, upper_pct, lower_pct):
    if not tm or not tm.get("ok"):
        return make_role("TIMEMACHINE", "gray", 0, "타임머신 표본 부족", "중립 · 0.0")
    diff = (tm["probTargetPct"] or 0) - (tm["probLowerPct"] or 0)
    sc = cap(diff, -100.0, 100.0)
    st = state_of(sc)
    hl = "10,000회 시뮬 · 상단(+%.1f%%) %.2f%% vs 하단(%.1f%%) %.2f%%" % (
        upper_pct, tm["probTargetPct"], lower_pct, tm["probLowerPct"])
    return make_role("TIMEMACHINE", st, sc, hl)


def role_risk(cand, pf, ind):
    pc = int(pf.get("positionsCount") or 0)
    mp = int(pf.get("maxPositions") or 5)
    if pf.get("haltedEntries"):
        return make_role("RISK", "blue", -40, "일일 손실 한도 도달 — 당일 가상 진입 중단", "파랑 · -40.0")
    if ind.get("overheated"):
        return make_role("RISK", "blue", -30, "과열 구간 — 가상 진입 보류", "파랑 · -30.0")
    if pc >= mp:
        return make_role("RISK", "gray", 0, "최대 가상 포지션 %d/%d 도달" % (pc, mp), "중립 · 0.0")
    return make_role("RISK", "red", 25, "리스크 한도 통과 (%d/%d)" % (pc, mp), "빨강 · 25.0")


def build_entry_guide(ind, upper_pct, lower_pct, tm):
    price = ind["price"]
    hi = ind["high20"] if ind.get("high20") else price
    s20 = ind["sma20"] if ind.get("sma20") else price
    low_z = min(price, s20) * 0.985
    high_z = max(min(price, s20) * 1.005, low_z * 1.005)
    target = price * (1.0 + upper_pct / 100.0)
    stop = price * (1.0 + lower_pct / 100.0)
    rr = None
    if upper_pct > 0 and lower_pct < 0:
        rr = round(abs(upper_pct / lower_pct), 2)
    breakout = max(price, hi) * 1.002
    return {
        "pullbackZone": {"low": r2(low_z), "high": r2(high_z)},
        "breakoutPrice": r2(breakout),
        "targetPrice": r2(target),
        "stopPrice": r2(stop),
        "rrRatio": ("%.2f" % rr) if rr is not None else "–",
        "supportBasis": "20일선 %.1f%% 이격" % (((price / s20) - 1.0) * 100.0 if s20 else 0.0),
    }


def audit_words(payload) -> dict:
    try:
        blob = json.dumps(payload, ensure_ascii=False)
    except Exception:
        blob = str(payload)
    hits = [w for w in FORBIDDEN_WORDS if w in blob]
    return {"ok": len(hits) == 0, "hits": hits, "checked": len(FORBIDDEN_WORDS)}


# ═══════════════════════════════════════════════════════════════════════════
# 원장 (ledger)
# ═══════════════════════════════════════════════════════════════════════════
def fresh_ledger(settings=None):
    st = dict(DEFAULT_SETTINGS)
    if settings:
        st.update({k: settings[k] for k in DEFAULT_SETTINGS if k in settings})
    norm_money_settings(st)
    cap = float(st["capital_krw"])
    t = iso_now()
    return {
        "schema": SCHEMA_LEDGER,
        "app": "donjul-radar-engine",
        "engine_version": ENGINE_VERSION,
        "capital_krw": cap,
        "start_date": START_DATE,
        "created_at": t,
        "updated_at": t,
        "total_runs": 0,
        "run_log": [],
        "settings": st,
        "cash_krw": cap,
        "positions": [],
        "trades": [],
        "equity_curve": [],
        "daily_summary": [],
        "monthly_summary": [],
        "daily_equity": [],
        "net_state": {"consecutive_errors": 0, "backoff_until": None, "backoff_seconds": 0,
                      "last_429_at": None, "last_ok_at": None, "last_error": None},
        "stats": {
            "total_runs": 0, "first_started_at": t, "active_days": 0,
            "wins": 0, "losses": 0, "closed_trades": 0, "realized_pnl_krw": 0, "total_fees_krw": 0,
            "peak_equity_krw": cap, "max_drawdown_pct": 0.0, "archived_trade_count": 0,
        },
        "capital_history": [],
        "portfolio": {
            "capitalKrw": cap, "equityKrw": cap,
            "cashKrw": cap, "investedKrw": 0.0,
            "exposurePct": 0.0, "netPnlKrw": 0.0, "netPnlPct": 0.0,
            "winRatePct": None, "mddPct": 0.0, "roundCount": 0,
            "maxPositions": int(st["candidate_count"]), "haltedEntries": False,
            "positionsCount": 0,
        },
        "last_radar": None,
        "candidates": [],
        "last_run_at": None,
        "last_run_status": "never",
        "data_freshness": "UNKNOWN",
        "data_source": "Yahoo Finance 공개 chart API (무료 · API 키 0)",
        "fx_usdkrw": 1400.0,
        "trade_cost_note": "가상 체결 비용: 매수 0.03%% / 매도 KR 0.23%%(수수료+거래세) · US 0.03%%",
        "guards": {"realOrders": 0, "brokerLinked": False, "withdrawAllowed": False, "realMoneyKrw": 0},
        "word_audit": {"ok": True, "hits": [], "checked": len(FORBIDDEN_WORDS)},
        "legal": LEGAL,
        "reset_history": [],
    }


def ledger_capital(led):
    try:
        v = float(led.get("capital_krw") or 0)
    except Exception:
        v = 0.0
    return v if v > 0 else float(CAPITAL_KRW)


def apply_capital_change(led, new_capital):
    """시작 자본금 변경 — 기존 현금에 차액만 안전 가감 (포지션·체결·자산곡선 보존)"""
    nc = safe_float(new_capital)
    if nc is None or nc <= 0:
        return {"ok": False, "error": "시작 자본금은 1원 이상으로 입력해 주세요."}
    nc = float(min(1_000_000_000_000, round(nc)))
    old = ledger_capital(led)
    diff = nc - old
    cash = float(led.get("cash_krw") or 0.0)
    applied = diff
    partial = False
    if cash + applied < 0:
        applied = -cash
        partial = True
    led["cash_krw"] = cash + applied
    led["capital_krw"] = nc
    led.setdefault("settings", {})["capital_krw"] = int(nc)
    led.setdefault("capital_history", []).append(
        {"at": iso_now(), "from": old, "to": nc, "diff": applied, "partial": partial})
    led["capital_history"] = led["capital_history"][-50:]
    try:
        stc = ensure_stats(led)
        stc["peak_equity_krw"] = max(float(stc.get("peak_equity_krw") or 0.0) + applied, float(led.get("cash_krw") or 0.0))
    except Exception:
        pass
    refresh_portfolio(led, float(led.get("fx_usdkrw") or 1400))
    return {"ok": True, "from": old, "to": nc, "diff": applied, "partial": partial}


def ledger_path(data_dir):
    return os.path.join(data_dir, "ledger.json")


def snapshot_path(data_dir):
    return os.path.join(data_dir, "market_snapshot.json")


def load_ledger(data_dir):
    p = ledger_path(data_dir)
    if not os.path.exists(p):
        return fresh_ledger()
    with open(p, encoding="utf-8") as f:
        led = json.load(f)
    base = fresh_ledger(led.get("settings"))
    for k, v in base.items():
        led.setdefault(k, v)
    for k in DEFAULT_SETTINGS:
        led["settings"].setdefault(k, DEFAULT_SETTINGS[k])
    norm_money_settings(led["settings"])
    if not isinstance(led.get("capital_history"), list):
        led["capital_history"] = []
    if not isinstance(led.get("daily_summary"), list):
        led["daily_summary"] = []
    ensure_stats(led)
    compact_ledger(led)
    return led


def save_json_atomic(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    # compact JSON (공백 0) — ledger.json 용량 상한(≤300KB) 유지에 유리
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def backup_ledger(data_dir, reason="manual"):
    p = ledger_path(data_dir)
    if not os.path.exists(p):
        return None
    bdir = os.path.join(data_dir, "backups")
    os.makedirs(bdir, exist_ok=True)
    stamp = now_kst().strftime("%Y%m%d-%H%M%S")
    bp = os.path.join(bdir, "ledger_%s_%s.json" % (stamp, reason))
    with open(p, "rb") as src, open(bp, "wb") as dst:
        dst.write(src.read())
    return bp


# ═══════════════════════════════════════════════════════════════════════════
# 포트폴리오 계산
# ═══════════════════════════════════════════════════════════════════════════
def compute_mdd(equity_curve, capital):
    # 곡선 자체의 고점 기준 낙폭 (시작 자본금 차액 반영 후에도 MDD 왜곡 0)
    peak = None
    mdd = 0.0
    for e in equity_curve or []:
        v = safe_float(e.get("equityKrw"))
        if v is None:
            continue
        if peak is None:
            peak = v
        if v > peak:
            peak = v
        if peak > 0:
            dd = (peak - v) / peak * 100.0
            if dd > mdd:
                mdd = dd
    return round(mdd, 2)


def refresh_portfolio(led, fx):
    positions = led.get("positions") or []
    for p in positions:
        lp = safe_float(p.get("lastPx"))
        ep = safe_float(p.get("entryPx"))
        if lp is None or ep is None:
            continue
        p["unrealPct"] = round((lp - ep) / ep * 100.0, 2)
        qty = safe_float(p.get("qty"), 0.0) or 0.0
        p["unrealKrw"] = round(qty * (lp - ep) * (fx if p.get("market") == "US" else 1.0), 0)
    invested_krw = 0.0
    for p in positions:
        lp = safe_float(p.get("lastPx"), safe_float(p.get("entryPx"), 0.0)) or 0.0
        qty = safe_float(p.get("qty"), 0.0) or 0.0
        invested_krw += qty * lp * (fx if p.get("market") == "US" else 1.0)
    cash = float(led.get("cash_krw") or 0.0)
    capital = float(led.get("capital_krw") or CAPITAL_KRW)
    equity = cash + invested_krw
    trades = led.get("trades") or []
    st = led.get("stats") if isinstance(led.get("stats"), dict) else {}
    closed = int(st.get("closed_trades") if st.get("closed_trades") is not None else len(trades))
    wins = int(st.get("wins") if st.get("wins") is not None else sum(1 for t in trades if (safe_float(t.get("netPnlPct"), 0.0) or 0) > 0))
    losses = int(st.get("losses") if st.get("losses") is not None else (closed - wins))
    win_rate = round(wins / closed * 100.0, 1) if closed else None
    mdd = max(compute_mdd(led.get("equity_curve"), capital), float(st.get("max_drawdown_pct") or 0.0))
    gross_win = sum((safe_float(t.get("netPnlKrw"), 0.0) or 0) for t in trades if (safe_float(t.get("netPnlKrw"), 0.0) or 0) > 0)
    gross_loss = sum(-(safe_float(t.get("netPnlKrw"), 0.0) or 0) for t in trades if (safe_float(t.get("netPnlKrw"), 0.0) or 0) < 0)
    pf = {
        "capitalKrw": round(capital, 0),
        "equityKrw": round(equity, 0),
        "cashKrw": round(cash, 0),
        "investedKrw": round(invested_krw, 0),
        "exposurePct": round(invested_krw / equity * 100.0, 1) if equity > 0 else 0.0,
        "netPnlKrw": round(equity - capital, 0),
        "netPnlPct": round((equity - capital) / capital * 100.0, 2) if capital else 0.0,
        "winRatePct": win_rate,
        "mddPct": round(mdd, 2),
        "roundCount": int(led.get("total_runs") or 0),
        "maxPositions": int(led["settings"].get("candidate_count") or 6),
        "haltedEntries": bool(led.get("halted_entries") or False),
        "positionsCount": len(positions),
        "tradesCount": closed,
        "wins": wins, "losses": losses,
        "feesKrw": round(float(st.get("total_fees_krw") or 0.0)),
        "realizedPnlKrw": round(float(st.get("realized_pnl_krw") or 0.0)),
        "archivedTrades": int(st.get("archived_trade_count") or 0),
        "profitFactor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
    }
    led["portfolio"] = pf
    return pf


def start_of_day_equity(led):
    """오늘 시작 시점 가상 자산 — daily_summary 의 직전 날짜 마지막 값(없으면 capital)"""
    today = now_kst().strftime("%Y-%m-%d")
    ds = led.get("daily_summary") or []
    prev = None
    for d in ds:
        if d.get("date") and d["date"] < today:
            prev = d
    if prev and safe_float(prev.get("close")):
        return float(prev["close"])
    for d in reversed(ds):
        if d.get("date") == today and safe_float(d.get("open")):
            return float(d["open"])
    return float(led.get("capital_krw") or CAPITAL_KRW)


# ═══════════════════════════════════════════════════════════════════════════
# 스캔 점수 · 후보 선별
# ═══════════════════════════════════════════════════════════════════════════
def scan_score(q, ind, strategy_mode="balanced"):
    """후보 정렬 점수 — balanced(기존 균형) / scalp_flow(⚡ 단타 수급 우선: FLOW 비중 확대 + 동적 수급 +15)"""
    if strategy_mode == "scalp_flow":
        return scan_score_scalp_flow(q, ind)
    sc = 0.0
    sc += cap(ind["changePct"], -15.0, 15.0) * 0.8
    sc += cap(ind["ret5"], -20.0, 20.0) * 0.55
    sc += cap(ind["ret20"], -40.0, 40.0) * 0.35
    sc += 8.0 if (ind["sma20"] and ind["price"] >= ind["sma20"]) else -5.0
    sc += 5.0 if (ind["sma20"] and ind["sma60"] and ind["sma20"] >= ind["sma60"]) else -3.0
    sc -= cap(ind["vol_pct"] - 25.0, 0.0, 60.0) * 0.25
    return round(sc, 2)


def scan_score_scalp_flow(q, ind):
    """⚡ 단타 수급 우선 점수 — FLOW(거래량 배수·일변동성·당일 등락률) 비중 확대
       + 동적 수급 편입(source=dynamic_kr|dynamic_us · 매 회차 거래대금/거래량/상승률 TOP) +15 가산.
       (점수는 후보 정렬용 — 과열·폭락 등 RISK 차단은 7역할 판정이 그대로 걸러낸다)"""
    sc = 0.0
    chg = ind["changePct"]
    vr = ind.get("vol_ratio") or 1.0
    sc += cap(chg, -15.0, 15.0) * 1.10
    sc += cap(ind["ret5"], -20.0, 20.0) * 0.30
    sc += cap(ind["ret20"], -40.0, 40.0) * 0.12
    sc += 6.0 if (ind["sma20"] and ind["price"] >= ind["sma20"]) else -6.0
    sc += 3.0 if (ind["sma20"] and ind["sma60"] and ind["sma20"] >= ind["sma60"]) else -3.0
    # ── FLOW 비중 확대 ──
    sc += cap((vr - 1.0) * 14.0, -14.0, 42.0)                 # 거래량 배수(평균 20일 대비)
    sc += cap(chg, -12.0, 12.0) * 1.25                        # 당일 등락률
    sc += cap(ind.get("vol_of_day") or 0.0, 0.0, 12.0) * 0.9  # 일변동성
    if chg > 0 and vr >= 1.5:
        sc += 10.0                                             # 거래량 실린 상승
    sc -= cap(ind["vol_pct"] - 25.0, 0.0, 60.0) * 0.08
    if (q.get("source") or "") in ("dynamic_kr", "dynamic_us"):
        sc += 15.0                                             # 동적 수급 TOP 우선 가산
    if ind.get("overheated"):
        sc = min(sc, 25.0)                                     # 과열(당일 +12%·RSI 78·20일선 +25% 이격)은 정렬 상한 25점 → 7역할 RISK 보류 유지 + 비과열 수급주가 TOP 6 로
    return round(sc, 2)


def kind_of(q, ind):
    if ind["changePct"] >= 5.0:
        return "당일 급등"
    if ind["sma20"] and ind["sma60"] and ind["price"] > ind["sma20"] > ind["sma60"]:
        return "우상향 추세"
    return "관찰 후보"


# ═══════════════════════════════════════════════════════════════════════════
# 한 회차(round) 실행
# ═══════════════════════════════════════════════════════════════════════════
def run_cycle(led, snapshot, source="actions"):
    """ledger 를 제자리에서 갱신(누적)하고 run_log 항목을 반환."""
    t0 = time.time()
    settings = led["settings"]
    upper = float(settings["upper_pct"])
    lower = float(settings["lower_pct"])
    trail = float(settings["trail_pct"])
    max_pick = max(1, int(settings["candidate_count"]))
    scope = str(settings.get("market_scope") or "ALL").upper()
    strategy_mode = settings.get("strategy_mode") if settings.get("strategy_mode") in STRATEGY_MODES else "scalp_flow"
    settings["strategy_mode"] = strategy_mode
    fx = float(snapshot.get("fx_usdkrw") or led.get("fx_usdkrw") or 1400.0)
    led["fx_usdkrw"] = round(fx, 2)

    run_no = int(led.get("total_runs") or 0) + 1
    at = iso_now()
    led["total_runs"] = run_no
    ledger_version = ENGINE_VERSION

    quotes = snapshot.get("quotes") or []
    q_by_sym = {q["symbol"]: q for q in quotes}
    ind_by_sym = {}
    for q in quotes:
        try:
            ind_by_sym[q["symbol"]] = indicators(q)
        except Exception:
            continue
    fresh = "LIVE" if quotes else "STALE"
    led["data_freshness"] = fresh
    led["snapshot_at"] = snapshot.get("at")
    led["last_run_at"] = at

    if not quotes:
        # 정직한 STALE — 가짜 수익률·가짜 체결 0건
        led["halted_entries"] = False
        pf = refresh_portfolio(led, fx)
        led["last_run_status"] = "stale"
        rec = {
            "run": run_no, "at": short_at(at), "source": source, "status": "stale",
            "data_freshness": "STALE", "scanCount": 0, "candidates": 0,
            "entered": 0, "exited": 0, "equityKrw": int(round(pf["equityKrw"])), "pnlPct": nshort(pf["netPnlPct"]),
        }
        led["run_log"].append(rec)
        led["run_log"] = led["run_log"][-CAPS["RUN_LOG"]:]
        led["equity_curve"].append({
            "run": run_no, "at": short_at(at), "equityKrw": int(round(pf["equityKrw"])), "pnlPct": nshort(pf["netPnlPct"]),
        })
        led["equity_curve"] = compact_equity_curve(led["equity_curve"], CAPS["EQUITY"])
        st0 = ensure_stats(led)
        st0["total_runs"] = run_no
        if not st0.get("first_started_at"):
            st0["first_started_at"] = at
        led["updated_at"] = at
        return rec

    # ── 1) 보유 가상 포지션 갱신 · 자동 가상 정리 ────────────────────────
    auto_closed = []
    still = []
    for p in led.get("positions") or []:
        q = q_by_sym.get(p.get("ySymbol"))
        ind = ind_by_sym.get(p.get("ySymbol")) if q else None
        if q and ind:
            px = float(ind["price"])
            p["lastPx"] = r2(px)
            p["lastPxKrw"] = round(px * (fx if p.get("market") == "US" else 1.0), 0)
            p["lastAt"] = at
            p["peakPx"] = r2(max(float(p.get("peakPx") or px), px))
            p["unrealPct"] = round((px - float(p["entryPx"])) / float(p["entryPx"]) * 100.0, 2)
        exit_reason = None
        lp = safe_float(p.get("lastPx"))
        if lp is not None:
            if lp >= float(p["targetPx"]):
                exit_reason = "상단 목표 도달"
            elif lp <= float(p["stopPx"]):
                exit_reason = "하단 기준 도달"
            elif float(p.get("peakPx") or 0) > float(p["entryPx"]):
                dd = (float(p["peakPx"]) - lp) / float(p["peakPx"]) * 100.0
                if dd >= trail:
                    exit_reason = "고점 대비 추적 정리"
        if exit_reason and lp is not None:
            market_mult = fx if p.get("market") == "US" else 1.0
            qty = float(p["qty"])
            ep = float(p["entryPx"])
            buy_fee = qty * ep * market_mult * (BUY_FEE_PCT / 100.0)
            sell_fee_pct = SELL_FEE_PCT_KR if p.get("market") == "KR" else SELL_FEE_PCT_US
            sell_fee = qty * lp * market_mult * (sell_fee_pct / 100.0)
            gross_krw = qty * (lp - ep) * market_mult
            net_krw = gross_krw - buy_fee - sell_fee
            cost_krw = qty * ep * market_mult
            net_pct = (net_krw / cost_krw * 100.0) if cost_krw else 0.0
            led["cash_krw"] = float(led["cash_krw"]) + qty * lp * market_mult - sell_fee
            stx = ensure_stats(led)
            stx["closed_trades"] = int(stx.get("closed_trades") or 0) + 1
            if net_pct > 0:
                stx["wins"] = int(stx.get("wins") or 0) + 1
            elif net_pct < 0:
                stx["losses"] = int(stx.get("losses") or 0) + 1
            stx["realized_pnl_krw"] = int(round(float(stx.get("realized_pnl_krw") or 0) + net_krw))
            stx["total_fees_krw"] = int(round(float(stx.get("total_fees_krw") or 0) + sell_fee + buy_fee))
            tr = {
                "id": "T%d-%s" % (run_no, p.get("code")),
                "symbol": p.get("symbol"), "code": p.get("code"), "name": p.get("name"),
                "market": p.get("market"), "kind": p.get("kind"), "qty": qty,
                "entryPx": nshort(ep), "exitPx": nshort(lp),
                "entryPxKrw": nshort(p.get("entryPxKrw")), "exitPxKrw": int(round(lp * market_mult)),
                "entryAt": short_at(p.get("entryAt")), "exitAt": short_at(at),
                "entryRound": p.get("entryRound"), "exitRound": run_no,
                "holdRuns": run_no - int(p.get("entryRound") or run_no),
                "netPnlPct": nshort(round(net_pct, 2)), "netPnlKrw": int(round(net_krw)),
                "result": "익" if net_pct > 0 else ("손" if net_pct < 0 else "본전"),
                "reason": exit_reason,
            }
            led["trades"].append(tr)
            auto_closed.append(tr)
            if len(led["trades"]) > CAPS["TRADES"]:
                drop_n = len(led["trades"]) - CAPS["TRADES"]
                led["trades"] = led["trades"][drop_n:]
                ensure_stats(led)["archived_trade_count"] = int(led["stats"].get("archived_trade_count") or 0) + drop_n
        else:
            if lp is None:
                p["lastPx"] = p.get("lastPx", p.get("entryPx"))
                p["lastPxKrw"] = p.get("lastPxKrw", p.get("entryPxKrw"))
            still.append(p)
    led["positions"] = still

    # ── 2) 일일 손실 한도 · 오늘 시작 자산 ────────────────────────────────
    sod = start_of_day_equity(led)
    pf_pre = refresh_portfolio(led, fx)
    day_pnl_pct = ((pf_pre["equityKrw"] - sod) / sod * 100.0) if sod else 0.0
    halted = day_pnl_pct <= -3.0
    led["halted_entries"] = bool(halted)

    # ── 3) 시장 스캔 · 후보 선별 ──────────────────────────────────────────
    scope_quotes = []
    for q in quotes:
        mk = q.get("market")
        if scope == "KR" and mk != "KR":
            continue
        if scope == "US" and mk != "US":
            continue
        ind = ind_by_sym.get(q["symbol"])
        if not ind:
            continue
        scope_quotes.append((q, ind, scan_score(q, ind, strategy_mode)))

    scope_quotes.sort(key=lambda x: x[2], reverse=True)
    picked = scope_quotes[:max_pick]
    held_syms = {p.get("ySymbol") for p in led["positions"]}

    # ── 4) 7역할 판정 ───────────────────────────────────────────────────
    candidates = []
    opened = []
    for q, ind, sscore in picked:
        kind = kind_of(q, ind)
        tm = timemachine(q.get("closes") or [],
                         ind["price"], upper, lower, horizon=10,
                         n_sims=int(SIM_COUNT_OVERRIDE) if SIM_COUNT_OVERRIDE else 10000,
                         seed=1000 * run_no + (sum(ord(ch) for ch in q["symbol"]) % 997))
        r_macro = role_macro(q, snapshot, q.get("market"))
        r_chart = role_chart(ind)
        r_flow = role_flow(ind)
        r_tm = role_timemachine(tm, upper, lower)
        r_risk = role_risk(q, pf_pre, ind)
        signal = [r_macro, r_chart, r_flow, r_tm]
        votes = {"red": 0, "blue": 0, "gray": 0}
        for r in signal:
            votes[r["state"]] += 1
        cons_score = round(sum(r["score"] for r in signal) / len(signal), 1)
        if cons_score >= 12.0 and votes["red"] >= 2:
            verdict, vlabel = "red", "빨강 우위"
        elif cons_score <= -12.0 and votes["blue"] >= 2:
            verdict, vlabel = "blue", "파랑 우위"
        else:
            verdict, vlabel = "gray", "중립"
        overheated = bool(ind.get("overheated"))
        eligible = (verdict == "red" and not overheated and not halted and
                    (tm.get("probTargetPct") or 0) >= (tm.get("probLowerPct") or 0))
        if halted:
            action, action_label, reason = "blocked", "가상 진입 중단", "일일 손실 한도 도달"
        elif overheated:
            action, action_label, reason = "blocked", "가상 진입 보류", "과열 구간 — 관찰"
        elif verdict != "red":
            action, action_label, reason = "watch", "가상 진입 보류", vlabel + " — 관찰"
        elif q["symbol"] in held_syms:
            action, action_label, reason = "holding", "가상 보유 유지", "이미 가상 보유 중"
        elif len(led["positions"]) + len(opened) >= max_pick:
            action, action_label, reason = "blocked", "가상 진입 보류", "최대 가상 포지션 %d/%d 도달" % (len(led["positions"]) + len(opened), max_pick)
        elif eligible:
            action, action_label, reason = "eligible", "가상 진입 조건 충족", "빨강 우위 · 리스크 한도 통과"
        else:
            action, action_label, reason = "watch", "가상 진입 보류", "확률 검증 대기"

        cand = {
            "symbol": q["code"], "ySymbol": q["symbol"], "name": q["name"],
            "market": q["market"], "kind": kind,
            "price": r2(ind["price"]), "changePct": r2(ind["changePct"]),
            "currency": q.get("currency"),
            "verdict": verdict, "verdictLabel": vlabel, "colorLabel": color_label(verdict),
            "consensusScore": cons_score, "votes": votes, "scanScore": sscore,
            "eligible": bool(eligible), "overheated": overheated,
            "entered": False, "action": action, "actionLabel": action_label, "reason": reason,
            "roles": [r_macro, r_chart, r_flow, r_tm, r_risk],
            "timemachine": tm,
            "entryGuide": build_entry_guide(ind, upper, lower, tm),
            "rsi14": r4(ind["rsi14"]), "sma20": r2(ind["sma20"]),
            "ret5": r2(ind["ret5"]), "ret20": r2(ind["ret20"]),
            "source": q.get("source") or "core",
            "flowTag": q.get("flow_tag"), "flowRank": q.get("flow_rank"),
            "volRatio": r2(ind.get("vol_ratio")),
        }

        # ── 5) 가상 진입 (eligible 이면) ───────────────────────────────
        if action == "eligible":
            market_mult = fx if q["market"] == "US" else 1.0
            px = float(ind["price"])
            cash_avail = float(led["cash_krw"])
            eq_now = float(pf_pre.get("equityKrw") or ledger_capital(led))
            omode = str(settings.get("order_mode") or "equal")
            if omode == "amount" and float(settings.get("order_amount_krw") or 0) > 0:
                alloc = min(cash_avail, float(settings["order_amount_krw"]))
            elif omode == "pct" and float(settings.get("order_pct") or 0) > 0:
                alloc = min(cash_avail, eq_now * float(settings["order_pct"]) / 100.0)
            else:
                alloc = min(cash_avail, (eq_now / max_pick) * 0.98)
            qty = math.floor((alloc / (px * market_mult)) if px * market_mult > 0 else 0)
            if qty >= 1:
                notional_krw = qty * px * market_mult
                fee = notional_krw * (BUY_FEE_PCT / 100.0)
                while qty >= 1 and notional_krw + fee > cash_avail:
                    qty -= 1
                    notional_krw = qty * px * market_mult
                    fee = notional_krw * (BUY_FEE_PCT / 100.0)
            if qty >= 1:
                led["cash_krw"] = cash_avail - notional_krw - fee
                ste = ensure_stats(led)
                ste["total_fees_krw"] = int(round(float(ste.get("total_fees_krw") or 0) + fee))
                if not ste.get("first_started_at"):
                    ste["first_started_at"] = at
                pos = {
                    "id": "P%d-%s" % (run_no, q["code"]),
                    "symbol": q["symbol"], "ySymbol": q["symbol"], "code": q["code"],
                    "name": q["name"], "market": q["market"], "kind": kind,
                    "qty": qty,
                    "entryPx": r2(px), "entryPxKrw": round(px * market_mult, 0),
                    "entryAt": short_at(at), "entryRound": run_no,
                    "entryFx": round(fx, 2),
                    "targetPct": upper, "stopPct": lower, "trailPct": trail,
                    "targetPx": r2(px * (1.0 + upper / 100.0)),
                    "stopPx": r2(px * (1.0 + lower / 100.0)),
                    "peakPx": r2(px),
                    "lastPx": r2(px), "lastPxKrw": round(px * market_mult, 0), "lastAt": at,
                    "unrealPct": 0.0, "unrealKrw": 0,
                    "entryGuide": cand["entryGuide"],
                    "timemachine": {"probTargetPct": tm.get("probTargetPct"), "probLowerPct": tm.get("probLowerPct")},
                    "roles": [{"id": r["id"], "state": r["state"], "score": r["score"]} for r in cand["roles"]],
                    "consensusScore": cons_score,
                }
                led["positions"].append(pos)
                opened.append(pos)
                cand["entered"] = True
                cand["action"] = "entered"
                cand["actionLabel"] = "가상 진입 실행"
                cand["reason"] = "7역할 합의 빨강 우위 — 가상 자금 %s원 투입" % format(qty * px * market_mult, ",.0f")
        candidates.append(cand)

    # ── 6) 포트폴리오 갱신 · 자산곡선 누적 ───────────────────────────────
    pf = refresh_portfolio(led, fx)

    # AUDITOR 역할 (원장 감사)
    wa = audit_words({"candidates": candidates,
                      "last_radar": {"roles": candidates[0]["roles"] if candidates else []}})
    r_auditor = make_role(
        "AUDITOR", "red" if wa["ok"] else "blue",
        30 if wa["ok"] else -30,
        "금지 단어 0건 · 원장 누적 %d회 · 가상 청산 %d건 · 승률 %s" % (
            run_no, len(led["trades"]),
            ("%.1f%%" % pf["winRatePct"]) if pf["winRatePct"] is not None else "–"),
        ("통과 · " if wa["ok"] else "주의 · ") + "금지 단어 %d/%d" % (len(wa["hits"]), wa["checked"]))

    # 집중 후보: 이번 회차 진입 > 합의점수 최고
    focus = None
    for c in candidates:
        if c["entered"]:
            focus = c
            break
    if focus is None and candidates:
        focus = sorted(candidates, key=lambda c: c["consensusScore"], reverse=True)[0]

    def with_executor(c):
        cc = copy.deepcopy(c)
        if cc["entered"]:
            e_st, e_sc = "red", 30.0
        elif cc["action"] == "eligible":
            e_st, e_sc = "red", 20.0
        elif cc["action"] in ("blocked",):
            e_st, e_sc = "blue", -20.0
        elif cc["action"] == "holding":
            e_st, e_sc = "gray", 0.0
        else:
            e_st, e_sc = "gray", 0.0
        ex = make_role("EXECUTOR", e_st, e_sc, cc["actionLabel"] + (" — " + cc["reason"] if cc["reason"] else ""))
        roles7 = [r for r in cc["roles"] if r["id"] != "RISK"]
        # 순서: MACRO, CHART, FLOW, TIMEMACHINE, RISK, EXECUTOR, AUDITOR
        ordered = []
        for rid, _full in ROLE_META:
            if rid == "EXECUTOR":
                ordered.append(ex)
            elif rid == "AUDITOR":
                ordered.append(r_auditor)
            else:
                for r in cc["roles"]:
                    if r["id"] == rid:
                        ordered.append(r)
                        break
        cc["roles"] = ordered
        return cc

    candidates = [with_executor(c) for c in candidates]
    if focus is not None:
        focus = with_executor(focus)

    led["candidates"] = candidates
    led["last_radar"] = {
        "at": at, "run": run_no,
        "symbol": focus["symbol"] if focus else None,
        "name": focus["name"] if focus else None,
        "market": focus["market"] if focus else None,
        "price": focus["price"] if focus else None,
        "changePct": focus["changePct"] if focus else None,
        "verdict": focus["verdict"] if focus else "gray",
        "verdictLabel": focus["verdictLabel"] if focus else "중립",
        "consensusScore": focus["consensusScore"] if focus else 0,
        "votes": focus["votes"] if focus else {"red": 0, "blue": 0, "gray": 0},
        "roles": focus["roles"] if focus else [],
        "timemachine": focus["timemachine"] if focus else None,
        "entryGuide": focus["entryGuide"] if focus else None,
        "eligible": focus["eligible"] if focus else False,
        "entered": focus["entered"] if focus else False,
        "overheated": focus["overheated"] if focus else False,
        "action": focus["action"] if focus else "watch",
        "actionLabel": focus["actionLabel"] if focus else "관찰",
        "reason": focus["reason"] if focus else "",
        "scanCount": len(scope_quotes),
        "candidateCount": len(candidates),
        "strategyMode": strategy_mode,
        "source": focus.get("source") if focus else None,
        "flowTag": focus.get("flowTag") if focus else None,
        "volRatio": focus.get("volRatio") if focus else None,
        "focus": focus,
    }
    led["word_audit"] = wa
    led["last_run_status"] = "ok"
    led["last_run_at"] = at
    led["engine_version"] = ledger_version

    elapsed_ms = int((time.time() - t0) * 1000)
    rec = {
        "run": run_no, "at": short_at(at), "source": source, "status": "ok",
        "data_freshness": fresh, "scanCount": len(scope_quotes),
        "candidates": len(candidates),
        "strategy": strategy_mode,
        "entered": len(opened), "exited": len(auto_closed),
        "equityKrw": int(round(pf["equityKrw"])), "pnlPct": nshort(pf["netPnlPct"]),
        "focus": {"symbol": focus["symbol"], "name": focus["name"], "verdict": focus["verdict"]} if focus else None,
    }
    led["run_log"].append(rec)
    led["run_log"] = led["run_log"][-CAPS["RUN_LOG"]:]
    led["equity_curve"].append({
        "run": run_no, "at": short_at(at), "equityKrw": int(round(pf["equityKrw"])), "pnlPct": nshort(pf["netPnlPct"]),
    })
    led["equity_curve"] = compact_equity_curve(led["equity_curve"], CAPS["EQUITY"])

    # 일별 롤업(daily_summary) 1일 1행 — 최대 365행
    today = now_kst().strftime("%Y-%m-%d")
    st = ensure_stats(led)
    ds = led.setdefault("daily_summary", [])
    row = ds[-1] if (ds and ds[-1].get("date") == today) else None
    if row is None:
        row = {"date": today, "runs": 0, "trades": 0, "wins": 0, "losses": 0,
               "open": int(round(sod)), "close": int(round(pf["equityKrw"])),
               "high": int(round(pf["equityKrw"])), "low": int(round(pf["equityKrw"])), "pnl_krw": 0}
        ds.append(row)
    row["runs"] = int(row.get("runs") or 0) + 1
    row["close"] = int(round(pf["equityKrw"]))
    row["high"] = int(round(max(float(row.get("high") or pf["equityKrw"]), pf["equityKrw"])))
    row["low"] = int(round(min(float(row.get("low") or pf["equityKrw"]), pf["equityKrw"])))
    row["trades"] = int(row.get("trades") or 0) + len(auto_closed)
    for t in auto_closed:
        npv = safe_float(t.get("netPnlPct"), 0.0) or 0.0
        if npv > 0:
            row["wins"] = int(row.get("wins") or 0) + 1
        elif npv < 0:
            row["losses"] = int(row.get("losses") or 0) + 1
        row["pnl_krw"] = int(round(float(row.get("pnl_krw") or 0) + (safe_float(t.get("netPnlKrw"), 0.0) or 0.0)))
    if len(ds) > CAPS["DAILY"]:
        promote_daily_to_monthly(led)

    # 누적 통계(영구 카운터) — peak equity · MDD 갱신
    st["total_runs"] = run_no
    if not st.get("first_started_at"):
        st["first_started_at"] = at
    st["peak_equity_krw"] = max(float(st.get("peak_equity_krw") or 0), float(pf["equityKrw"]))
    if st["peak_equity_krw"] > 0:
        cur_dd = round((st["peak_equity_krw"] - pf["equityKrw"]) / st["peak_equity_krw"] * 100.0, 2)
        if cur_dd > float(st.get("max_drawdown_pct") or 0):
            st["max_drawdown_pct"] = cur_dd
    st["active_days"] = len(led["daily_summary"])
    led["stats"] = st
    pf["mddPct"] = round(max(float(pf.get("mddPct") or 0), float(st.get("max_drawdown_pct") or 0)), 2)
    pf["archivedTrades"] = int(st.get("archived_trade_count") or 0)
    pf["feesKrw"] = round(float(st.get("total_fees_krw") or 0))
    # 구 daily_equity 제거 (daily_summary 로 일원화 — 용량 절약)
    if "daily_equity" in led:
        try:
            del led["daily_equity"]
        except Exception:
            pass
    led["updated_at"] = at
    return rec


# ═══════════════════════════════════════════════════════════════════════════
# 실행 (CLI / 로컬 24h 스크립트 공용 API)
# ═══════════════════════════════════════════════════════════════════════════
def apply_overrides(led, market=None, upper_pct=None, lower_pct=None, trail_pct=None,
                    candidate_count=None, target_runs=None, interval_minutes=None,
                    interval_seconds=None, capital_krw=None, order_mode=None,
                    order_amount_krw=None, order_pct=None, strategy_mode=None):
    st = led["settings"]
    if strategy_mode in STRATEGY_MODES:
        st["strategy_mode"] = strategy_mode
    if market in ("ALL", "KR", "US"):
        st["market_scope"] = market
    if upper_pct is not None and float(upper_pct) > 0:
        st["upper_pct"] = float(upper_pct)
    if lower_pct is not None and float(lower_pct) < 0:
        st["lower_pct"] = float(lower_pct)
    if trail_pct is not None and float(trail_pct) > 0:
        st["trail_pct"] = float(trail_pct)
    if candidate_count is not None and int(candidate_count) >= 1:
        st["candidate_count"] = int(min(20, int(candidate_count)))
    if target_runs is not None and int(target_runs) >= 0:
        st["target_runs"] = int(target_runs)
    if interval_minutes is not None and int(interval_minutes) >= 1:
        st["interval_minutes"] = int(interval_minutes)
        st["interval_seconds"] = int(interval_minutes) * 60
    if interval_seconds is not None and int(interval_seconds) >= 2:
        st["interval_seconds"] = int(min(21600, int(interval_seconds)))
    if capital_krw is not None:
        # 자본금 인자: 새 원장이면 그대로 시작 자본, 기존 원장이면 차액 반영(기록 보존)
        try:
            nc = float(capital_krw)
            if nc > 0:
                st["capital_krw"] = int(round(nc))
                if abs(ledger_capital(led) - nc) > 0.5 and int(led.get("total_runs") or 0) > 0:
                    apply_capital_change(led, nc)
                elif not led.get("positions") and int(led.get("total_runs") or 0) == 0:
                    led["capital_krw"] = float(nc)
                    led["cash_krw"] = float(nc)
        except Exception:
            pass
    if order_mode in ("equal", "amount", "pct"):
        st["order_mode"] = order_mode
    if order_amount_krw is not None and float(order_amount_krw) > 0:
        st["order_amount_krw"] = int(round(float(order_amount_krw)))
    if order_pct is not None and float(order_pct) > 0:
        st["order_pct"] = float(min(100.0, float(order_pct)))
    norm_money_settings(st)
    refresh_portfolio(led, float(led.get("fx_usdkrw") or 1400))
    led["portfolio"]["maxPositions"] = int(st["candidate_count"])
    return led


def run_engine_once(data_dir, source="actions", overrides=None):
    led = load_ledger(data_dir)
    if overrides:
        apply_overrides(led, **overrides)

    snap = None
    errors = []
    remain = backoff_remain_sec(led)
    old_p = snapshot_path(data_dir)
    old_snap = None
    if os.path.exists(old_p):
        try:
            with open(old_p, encoding="utf-8") as f:
                old_snap = json.load(f)
        except Exception:  # noqa: BLE001
            old_snap = None

    if remain > 0:
        # 429 백오프 중 — 외부 시세 호출 생략, 직전 스냅샷을 정직하게 'SNAPSHOT' 으로 표시
        errors.append("backoff %ds" % remain)
    else:
        gate = RateGate(FETCH_SPACING_S)
        held_extra = collect_held_extra(led)
        held_kr = sum(1 for h in held_extra if h["market"] == "KR")
        held_us = sum(1 for h in held_extra if h["market"] == "US")
        kr_slots = max(0, DYNAMIC_KR_MAX - held_kr)
        us_slots = max(0, DYNAMIC_US_MAX - held_us)
        plan = {"kr": [], "us": [], "kr_slots": kr_slots, "us_slots": us_slots,
                "sources_status": {"kr": "fallback", "us": "fallback"}, "source_notes": {}}
        try:
            core_codes = {u[1] for u in UNIVERSE}
            core_syms = {u[0] for u in UNIVERSE}
            exclude_codes = core_codes | {h["code"] for h in held_extra}
            exclude_syms = core_syms | {h["symbol"].upper() for h in held_extra}
            dyn = select_dynamic_flow(exclude_codes, exclude_syms, kr_slots, us_slots, gate)
            plan.update(dyn)
        except Exception as e:  # noqa: BLE001
            errors.append("dynamic: %s" % str(e)[:120])
        try:
            snap, errors = fetch_market(plan=plan, held_extra=held_extra, old_snap=old_snap, gate=gate)
        except Exception as e:  # noqa: BLE001
            snap, errors = {"quotes": []}, [str(e)]
        if snap.get("quotes"):
            note_net_success(led)
        else:
            st = 429 if any("429" in str(e) for e in errors) else None
            note_net_failure(led, status=st, msg="; ".join(errors[:2]))

    if not snap or not snap.get("quotes"):
        # 직전 스냅샷 캐시로 진행 (가짜 수익률 0 — 데이터 신선도를 SNAPSHOT/STALE 로 정직 표기)
        if old_snap:
            try:
                old = copy.deepcopy(old_snap)
                old["data_freshness"] = "SNAPSHOT" if remain > 0 or old.get("quotes") else "STALE"
                old["at"] = iso_now()
                old["errors"] = errors[:20]
                old["note"] = "직전 스냅샷 캐시 사용(429 백오프/오류) · 가격 변동 없음 · 점검용(투자 권유 아님)"
                snap = old
            except Exception:  # noqa: BLE001
                snap = {"quotes": [], "indices": {}, "fx_usdkrw": led.get("fx_usdkrw") or 1400.0,
                        "at": iso_now(), "data_freshness": "STALE", "errors": errors[:20]}
        else:
            snap = {"quotes": [], "indices": {}, "fx_usdkrw": led.get("fx_usdkrw") or 1400.0,
                    "at": iso_now(), "data_freshness": "STALE", "errors": errors[:20]}

    if snap.get("quotes"):
        save_json_atomic(snapshot_path(data_dir), snap)
    rec = run_cycle(led, snap, source=source)
    save_json_atomic(ledger_path(data_dir), led)
    return led, rec, snap


def main(argv=None):
    ap = argparse.ArgumentParser(description="🛰️ 돈줄스캐너 독립 24시간 모의투자 레이더 엔진")
    ap.add_argument("--runs", type=int, default=1, help="이번 호출에서 연속 실행할 횟수 (1~20)")
    ap.add_argument("--interval-s", type=int, default=0, help="연속 실행 사이 대기(초)")
    ap.add_argument("--market", default=None, help="ALL / KR / US (없으면 원장 설정 유지)")
    ap.add_argument("--upper-pct", type=float, default=None)
    ap.add_argument("--lower-pct", type=float, default=None)
    ap.add_argument("--trail-pct", type=float, default=None)
    ap.add_argument("--candidate-count", type=int, default=None)
    ap.add_argument("--target-runs", type=int, default=None, help="0=무한(24h 상시)")
    ap.add_argument("--interval-minutes", type=int, default=None)
    ap.add_argument("--interval-seconds", type=int, default=None)
    ap.add_argument("--capital-krw", type=float, default=None, help="시작 자본금(원) — 기존 원장이면 차액만 반영")
    ap.add_argument("--order-mode", default=None, choices=["equal", "amount", "pct"])
    ap.add_argument("--order-amount-krw", type=float, default=None, help="1회 매수 금액(원)")
    ap.add_argument("--order-pct", type=float, default=None, help="1회 매수 비중(%)")
    ap.add_argument("--strategy-mode", default=None, choices=list(STRATEGY_MODES), help="scalp_flow(⚡ 단타 수급 우선) / balanced(균형)")
    ap.add_argument("--apply-capital", type=float, default=None, help="기존 원장에 자본금 변경만 차액 반영하고 종료")
    ap.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    ap.add_argument("--source", default="actions")
    ap.add_argument("--reset", action="store_true", help="수동 초기화(반드시 백업 후)")
    ap.add_argument("--force", action="store_true", help="target_runs 에 도달했어도 강제 실행")
    ap.add_argument("--status", action="store_true", help="원장 상태만 출력")
    args = ap.parse_args(argv)

    data_dir = os.path.abspath(args.data_dir)
    os.makedirs(data_dir, exist_ok=True)

    if args.reset:
        bp = backup_ledger(data_dir, reason="before-reset")
        led = fresh_ledger()
        led["reset_history"].append({"at": iso_now(), "backup": os.path.relpath(bp, REPO_ROOT) if bp else None})
        save_json_atomic(ledger_path(data_dir), led)
        print("RESET 완료 · 백업: %s" % (bp or "없음"))
        return 0

    led = load_ledger(data_dir)
    if args.apply_capital is not None:
        res = apply_capital_change(led, args.apply_capital)
        if res.get("ok"):
            save_json_atomic(ledger_path(data_dir), led)
            print("자본금 반영 완료: %s → %s원 (차액 %+d원%s)" % (
                format(int(res["from"]), ","), format(int(res["to"]), ","), int(res["diff"]),
                " · 현금 부족으로 일부만" if res.get("partial") else ""))
            return 0
        print("실패:", res.get("error"))
        return 1

    if args.status:
        print(json.dumps({"total_runs": led.get("total_runs"), "settings": led.get("settings"),
                          "portfolio": led.get("portfolio"), "last_run_at": led.get("last_run_at"),
                          "last_run_status": led.get("last_run_status"),
                          "data_freshness": led.get("data_freshness"),
                          "stats": led.get("stats"), "net_state": led.get("net_state")}, ensure_ascii=False, indent=1))
        return 0

    if not args.reset and os.path.exists(ledger_path(data_dir)):
        pass

    overrides = {}
    if args.market:
        overrides["market"] = args.market
    if args.upper_pct is not None:
        overrides["upper_pct"] = args.upper_pct
    if args.lower_pct is not None:
        overrides["lower_pct"] = args.lower_pct
    if args.trail_pct is not None:
        overrides["trail_pct"] = args.trail_pct
    if args.candidate_count is not None:
        overrides["candidate_count"] = args.candidate_count
    if args.target_runs is not None:
        overrides["target_runs"] = args.target_runs
    if args.interval_minutes is not None:
        overrides["interval_minutes"] = args.interval_minutes
    if args.interval_seconds is not None:
        overrides["interval_seconds"] = args.interval_seconds
    if args.capital_krw is not None:
        overrides["capital_krw"] = args.capital_krw
    if args.order_mode is not None:
        overrides["order_mode"] = args.order_mode
    if args.order_amount_krw is not None:
        overrides["order_amount_krw"] = args.order_amount_krw
    if args.order_pct is not None:
        overrides["order_pct"] = args.order_pct
    if args.strategy_mode:
        overrides["strategy_mode"] = args.strategy_mode

    # target_runs 존중: 목표 도달 시 자동 휴면
    cur_target = int((overrides.get("target_runs") if "target_runs" in overrides else led["settings"].get("target_runs")) or 0)
    cur_runs = int(led.get("total_runs") or 0)
    if cur_target > 0 and cur_runs >= cur_target and not args.force:
        print("DORMANT · 누적 %d회 / 목표 %d회 도달 — 자동 휴면(실행 안 함)" % (cur_runs, cur_target))
        return 0

    n = max(1, min(20, args.runs))
    for i in range(n):
        led = load_ledger(data_dir)
        if overrides:
            apply_overrides(led, **overrides)
            save_json_atomic(ledger_path(data_dir), led)
        tgt = int(led["settings"].get("target_runs") or 0)
        if tgt > 0 and int(led.get("total_runs") or 0) >= tgt and not args.force:
            print("DORMANT · 누적 %d회 / 목표 %d회 도달 — 중지" % (int(led.get("total_runs") or 0), tgt))
            break
        led, rec, snap = run_engine_once(data_dir, source=args.source, overrides=None)
        ns = led.get("net_state") or {}
        bo_tx = (" · ⏳ 429 백오프 %ss" % ns.get("backoff_seconds")) if backoff_remain_sec(led) > 0 else ""
        print("RUN #%d · %s · 신선도 %s · 스캔 %d · 후보 %d · 진입 %d · 청산 %d · 가상자산 %s원 (%+.2f%%) · %dms%s" % (
            rec["run"], rec["at"], rec.get("data_freshness"), rec.get("scanCount", 0),
            rec.get("candidates", 0), rec.get("entered", 0), rec.get("exited", 0),
            format(int(rec.get("equityKrw") or 0), ","), rec.get("pnlPct", 0.0), rec.get("elapsedMs", 0), bo_tx))
        if i < n - 1 and args.interval_s > 0:
            time.sleep(args.interval_s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
