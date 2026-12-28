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
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ENGINE_VERSION = "1.0.0"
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
    # yahoo symbol, code, 한글명, market, kind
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
]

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
    "upper_pct": 5.0,          # 상단 목표 %
    "lower_pct": -5.0,         # 하단 기준 %
    "trail_pct": 3.0,          # 고점 대비 추적 정리 %
    "candidate_count": 6,      # 후보 수 · 최대 가상 포지션 수
    "market_scope": "ALL",     # ALL / KR / US
}

LEGAL = "점검용 · 투자 권유 아님 · 가상 모의 기록(실거래 0건 · 계좌 연동 없음)"


# ═══════════════════════════════════════════════════════════════════════════
# 유틸
# ═══════════════════════════════════════════════════════════════════════════
def now_kst() -> dt.datetime:
    return dt.datetime.now(KST)


def iso_now() -> str:
    return now_kst().replace(microsecond=0).isoformat()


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


def http_get_json(url: str, timeout: int = 20, retries: int = 2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "application/json,text/plain,*/*",
                "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                time.sleep(1.2 * (attempt + 1))
    raise RuntimeError("HTTP 실패: %s (%s)" % (url, last))


# ═══════════════════════════════════════════════════════════════════════════
# 시세 (Yahoo Finance 공개 chart API · API 키 0 · 무료)
# ═══════════════════════════════════════════════════════════════════════════
def fetch_chart(symbol: str):
    """Yahoo chart API 단일 심볼 조회 → {price, changePct, closes[], volumes[], currency, name}"""
    q = urllib.parse.quote(symbol, safe="")
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s"
           "?range=3mo&interval=1d&includePrePost=false" % q)
    j = http_get_json(url)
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
    return {
        "symbol": symbol,
        "price": float(price),
        "changePct": float(chg),
        "closes": closes[-70:],
        "volumes": volumes[-70:],
        "highs": highs[-70:],
        "lows": lows[-70:],
        "currency": meta.get("currency") or "",
        "name": meta.get("longName") or meta.get("shortName") or symbol,
    }


def fetch_fx_usdkrw(last_known=None):
    """USD/KRW — Yahoo KRW=X 우선, 실패 시 frankfurter.dev(무료·키 없음) → 마지막 값 → 1400"""
    try:
        c = fetch_chart("KRW=X")
        if c and c["price"] and 500 < c["price"] < 5000:
            return round(float(c["price"]), 2), "yahoo"
    except Exception:
        pass
    try:
        j = http_get_json("https://api.frankfurter.dev/v1/latest?base=USD&symbols=KRW", timeout=15)
        v = safe_float(((j or {}).get("rates") or {}).get("KRW"))
        if v:
            return round(float(v), 2), "frankfurter"
    except Exception:
        pass
    if last_known:
        return float(last_known), "ledger-last"
    return 1400.0, "fallback-default"


def fetch_market():
    """유니버스 + 지수 + 환율을 한 번에 조회 → (snapshot dict, errors list)"""
    errors = []
    quotes = []
    indices = {}

    def job(item):
        ysym = item[0].replace("IDX:", "")
        try:
            c = fetch_chart(ysym)
            return ("quote", item, c)
        except Exception as e:  # noqa: BLE001
            return ("err", item, str(e))

    tasks = [(u[0], u[1], u[2], u[3], u[4]) for u in UNIVERSE] + \
            [("IDX:" + i[0], i[0], i[1], i[2], "INDEX") for i in INDICES]
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(job, t) for t in tasks]
        for f in as_completed(futs):
            kind, item, payload = f.result()
            if kind == "err":
                errors.append("%s: %s" % (item[0], payload))
                continue
            ysym, code, name, market, knd = item
            c = payload
            if knd == "INDEX":
                indices[code] = {
                    "ySymbol": ysym.replace("IDX:", ""),
                    "name": name, "market": market,
                    "price": r4(c["price"]), "changePct": r4(c["changePct"]),
                    "closes": [r4(x) for x in c["closes"]],
                }
            else:
                quotes.append({
                    "symbol": ysym, "code": code, "name": name,
                    "market": market, "kind": knd,
                    "currency": c["currency"] or ("KRW" if market == "KR" else "USD"),
                    "price": r4(c["price"]), "changePct": r4(c["changePct"]),
                    "closes": [r4(x) for x in c["closes"]],
                    "volumes": [round(float(x), 0) for x in c["volumes"]],
                })

    # 정렬: 유니버스 순서 유지
    order = {u[0]: i for i, u in enumerate(UNIVERSE)}
    quotes.sort(key=lambda q: order.get(q["symbol"], 999))
    fx, fx_src = fetch_fx_usdkrw()
    snap = {
        "schema": SCHEMA_SNAPSHOT,
        "at": iso_now(),
        "data_freshness": "LIVE" if quotes else "STALE",
        "fx_usdkrw": fx,
        "fx_source": fx_src,
        "indices": indices,
        "quotes": quotes,
        "errors": errors[:10],
        "source": "Yahoo Finance 공개 chart API · API 키 0원 · 무료",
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
    t = iso_now()
    return {
        "schema": SCHEMA_LEDGER,
        "app": "donjul-radar-engine",
        "engine_version": ENGINE_VERSION,
        "capital_krw": CAPITAL_KRW,
        "start_date": START_DATE,
        "created_at": t,
        "updated_at": t,
        "total_runs": 0,
        "run_log": [],
        "settings": st,
        "cash_krw": float(CAPITAL_KRW),
        "positions": [],
        "trades": [],
        "equity_curve": [],
        "daily_equity": [],
        "portfolio": {
            "capitalKrw": float(CAPITAL_KRW), "equityKrw": float(CAPITAL_KRW),
            "cashKrw": float(CAPITAL_KRW), "investedKrw": 0.0,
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
    return led


def save_json_atomic(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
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
    peak = float(capital)
    mdd = 0.0
    for e in equity_curve or []:
        v = safe_float(e.get("equityKrw"))
        if v is None:
            continue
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
    wins = sum(1 for t in trades if safe_float(t.get("netPnlPct"), 0.0) and safe_float(t.get("netPnlPct"), 0.0) > 0)
    win_rate = round(wins / len(trades) * 100.0, 1) if trades else None
    mdd = compute_mdd(led.get("equity_curve"), capital)
    pf = {
        "capitalKrw": round(capital, 0),
        "equityKrw": round(equity, 0),
        "cashKrw": round(cash, 0),
        "investedKrw": round(invested_krw, 0),
        "exposurePct": round(invested_krw / equity * 100.0, 1) if equity > 0 else 0.0,
        "netPnlKrw": round(equity - capital, 0),
        "netPnlPct": round((equity - capital) / capital * 100.0, 2) if capital else 0.0,
        "winRatePct": win_rate,
        "mddPct": mdd,
        "roundCount": int(led.get("total_runs") or 0),
        "maxPositions": int(led["settings"].get("candidate_count") or 6),
        "haltedEntries": bool(led.get("halted_entries") or False),
        "positionsCount": len(positions),
        "tradesCount": len(trades),
    }
    led["portfolio"] = pf
    return pf


def start_of_day_equity(led):
    """오늘 시작 시점 가상 자산 — daily_equity 의 직전 날짜 마지막 값(없으면 capital)"""
    today = now_kst().strftime("%Y-%m-%d")
    de = led.get("daily_equity") or []
    prev = None
    for d in de:
        if d.get("date") and d["date"] < today:
            prev = d
    if prev and safe_float(prev.get("equityKrw")):
        return float(prev["equityKrw"])
    return float(led.get("capital_krw") or CAPITAL_KRW)


# ═══════════════════════════════════════════════════════════════════════════
# 스캔 점수 · 후보 선별
# ═══════════════════════════════════════════════════════════════════════════
def scan_score(q, ind):
    sc = 0.0
    sc += cap(ind["changePct"], -15.0, 15.0) * 0.8
    sc += cap(ind["ret5"], -20.0, 20.0) * 0.55
    sc += cap(ind["ret20"], -40.0, 40.0) * 0.35
    sc += 8.0 if (ind["sma20"] and ind["price"] >= ind["sma20"]) else -5.0
    sc += 5.0 if (ind["sma20"] and ind["sma60"] and ind["sma20"] >= ind["sma60"]) else -3.0
    sc -= cap(ind["vol_pct"] - 25.0, 0.0, 60.0) * 0.25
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
            "run": run_no, "at": at, "source": source, "status": "stale",
            "data_freshness": "STALE", "scanCount": 0, "candidates": 0,
            "entered": 0, "exited": 0, "equityKrw": pf["equityKrw"],
            "elapsedMs": int((time.time() - t0) * 1000),
            "note": "공개 시세 응답 없음 — 자산 변동 없음(정직 표시)",
        }
        led["run_log"].append(rec)
        led["run_log"] = led["run_log"][-400:]
        led["equity_curve"].append({
            "run": run_no, "at": at, "equityKrw": pf["equityKrw"], "cashKrw": pf["cashKrw"],
            "investedKrw": pf["investedKrw"], "pnlPct": pf["netPnlPct"],
            "data_freshness": "STALE",
        })
        led["equity_curve"] = led["equity_curve"][-5000:]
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
            tr = {
                "id": "T%d-%s" % (run_no, p.get("code")),
                "symbol": p.get("symbol"), "code": p.get("code"), "name": p.get("name"),
                "market": p.get("market"), "kind": p.get("kind"), "qty": qty,
                "entryPx": r2(ep), "exitPx": r2(lp),
                "entryPxKrw": r2(p.get("entryPxKrw")), "exitPxKrw": round(lp * market_mult, 0),
                "entryAt": p.get("entryAt"), "exitAt": at,
                "entryRound": p.get("entryRound"), "exitRound": run_no,
                "holdRuns": run_no - int(p.get("entryRound") or run_no),
                "netPnlPct": round(net_pct, 2), "netPnlKrw": round(net_krw, 0),
                "result": "익" if net_pct > 0 else ("손" if net_pct < 0 else "본전"),
                "reason": exit_reason,
                "targetPct": upper, "stopPct": lower, "trailPct": trail,
                "fxAtExit": round(fx, 2),
            }
            led["trades"].append(tr)
            auto_closed.append(tr)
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
        scope_quotes.append((q, ind, scan_score(q, ind)))

    scope_quotes.sort(key=lambda x: x[2], reverse=True)
    picked = scope_quotes[:max_pick]
    held_syms = {p.get("ySymbol") for p in led["positions"]}

    # ── 4) 7역할 판정 ───────────────────────────────────────────────────
    candidates = []
    opened = []
    for q, ind, sscore in picked:
        kind = kind_of(q, ind)
        tm = timemachine(q.get("closes") or [],
                         ind["price"], upper, lower, horizon=10, n_sims=10000,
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
        }

        # ── 5) 가상 진입 (eligible 이면) ───────────────────────────────
        if action == "eligible":
            market_mult = fx if q["market"] == "US" else 1.0
            px = float(ind["price"])
            cash_avail = float(led["cash_krw"])
            alloc = min(cash_avail, (float(led["capital_krw"]) / max_pick) * 0.98)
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
                pos = {
                    "id": "P%d-%s" % (run_no, q["code"]),
                    "symbol": q["symbol"], "ySymbol": q["symbol"], "code": q["code"],
                    "name": q["name"], "market": q["market"], "kind": kind,
                    "qty": qty,
                    "entryPx": r2(px), "entryPxKrw": round(px * market_mult, 0),
                    "entryAt": at, "entryRound": run_no,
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
        "focus": focus,
    }
    led["word_audit"] = wa
    led["last_run_status"] = "ok"
    led["last_run_at"] = at
    led["engine_version"] = ledger_version

    elapsed_ms = int((time.time() - t0) * 1000)
    rec = {
        "run": run_no, "at": at, "source": source, "status": "ok",
        "data_freshness": fresh, "scanCount": len(scope_quotes),
        "candidates": len(candidates),
        "entered": len(opened), "exited": len(auto_closed),
        "enteredKrw": round(sum(float(p["qty"]) * float(p["entryPxKrw"]) for p in opened), 0),
        "equityKrw": pf["equityKrw"], "pnlPct": pf["netPnlPct"],
        "elapsedMs": elapsed_ms,
        "focus": {"symbol": focus["symbol"], "name": focus["name"],
                  "verdict": focus["verdict"], "consensusScore": focus["consensusScore"]} if focus else None,
        "opened": [p["code"] for p in opened],
        "closed": [t["code"] + ":" + t["reason"] for t in auto_closed],
    }
    led["run_log"].append(rec)
    led["run_log"] = led["run_log"][-400:]
    led["equity_curve"].append({
        "run": run_no, "at": at, "equityKrw": pf["equityKrw"], "cashKrw": pf["cashKrw"],
        "investedKrw": pf["investedKrw"], "pnlPct": pf["netPnlPct"],
        "data_freshness": fresh,
    })
    led["equity_curve"] = led["equity_curve"][-5000:]

    # 일별 자산곡선 (마지막 스냅샷 유지)
    today = now_kst().strftime("%Y-%m-%d")
    de = led["daily_equity"]
    if de and de[-1].get("date") == today:
        de[-1].update({"equityKrw": pf["equityKrw"], "pnlPct": pf["netPnlPct"],
                       "runs": sum(1 for e in led["equity_curve"] if str(e.get("at", ""))[:10] == today)})
    else:
        de.append({"date": today, "equityKrw": pf["equityKrw"], "pnlPct": pf["netPnlPct"],
                   "runs": sum(1 for e in led["equity_curve"] if str(e.get("at", ""))[:10] == today)})
    led["daily_equity"] = de[-120:]
    led["updated_at"] = at
    return rec


# ═══════════════════════════════════════════════════════════════════════════
# 실행 (CLI / 로컬 24h 스크립트 공용 API)
# ═══════════════════════════════════════════════════════════════════════════
def apply_overrides(led, market=None, upper_pct=None, lower_pct=None, trail_pct=None,
                    candidate_count=None, target_runs=None, interval_minutes=None):
    st = led["settings"]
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
    led["portfolio"]["maxPositions"] = int(st["candidate_count"])
    return led


def run_engine_once(data_dir, source="actions", overrides=None):
    led = load_ledger(data_dir)
    if overrides:
        apply_overrides(led, **overrides)
    snap, errors = fetch_market()
    if not snap.get("quotes"):
        # 직전 스냅샷이 있으면 STALE 로 표기하고 그대로 실행(가격 변동 없음 정직 처리)
        old_p = snapshot_path(data_dir)
        if os.path.exists(old_p):
            try:
                with open(old_p, encoding="utf-8") as f:
                    old = json.load(f)
                old["data_freshness"] = "STALE"
                old["at"] = snap["at"]
                old["errors"] = errors[:10]
                snap = old
            except Exception:
                pass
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
    if args.status:
        print(json.dumps({"total_runs": led.get("total_runs"), "settings": led.get("settings"),
                          "portfolio": led.get("portfolio"), "last_run_at": led.get("last_run_at"),
                          "last_run_status": led.get("last_run_status"),
                          "data_freshness": led.get("data_freshness")}, ensure_ascii=False, indent=1))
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
        print("RUN #%d · %s · 신선도 %s · 스캔 %d · 후보 %d · 진입 %d · 청산 %d · 가상자산 %s원 (%+.2f%%) · %dms" % (
            rec["run"], rec["at"], rec.get("data_freshness"), rec.get("scanCount", 0),
            rec.get("candidates", 0), rec.get("entered", 0), rec.get("exited", 0),
            format(int(rec.get("equityKrw") or 0), ","), rec.get("pnlPct", 0.0), rec.get("elapsedMs", 0)))
        if i < n - 1 and args.interval_s > 0:
            time.sleep(args.interval_s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
