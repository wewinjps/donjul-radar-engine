#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🛰️ 돈줄스캐너 — PC 로컬 24시간 레이더 실행기 (선택 사용 · 표준 라이브러리만 · 추가 설치 0건)

  PC에서 이 파일을 실행하면
    1) 로컬 웹서버(http://127.0.0.1:8787)가 이 폴더의 홈피(index.html)를 열어 주고
    2) engine/radar_runner.py 의 독립 엔진을 지정 간격마다 24시간 자동 실행하며
    3) data/ledger.json · data/market_snapshot.json 에 **영구 누적 저장**한다.

  · 기존 donjul-api · Render · Aiven · nighthawk-command 호출 0회 (완전 독립)
  · 실돈 0원 · 계좌 연동 0건 · 출금 권한 0건 · API 키 0건(공개 시세만)
  · 브라우저 홈피(https://wewinjps.github.io/donjul-radar-engine/)의 PC 자동 순환과
    같은 원장 형식(data/ledger.json)을 쓰므로, 둘 중 편한 쪽으로 돌리면 된다.

사용 예:
  python run_local_24h.py                        # 30분 간격 · 무한(24시간 상시) · 브라우저 자동 열기
  python run_local_24h.py --interval-minutes 5   # 5분 간격
  python run_local_24h.py --runs 12              # 12회만 돌리고 종료
  python run_local_24h.py --once                 # 지금 1회만 실행하고 종료
  python run_local_24h.py --no-browser --port 8787
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
sys.path.insert(0, os.path.join(HERE, "engine"))

try:
    import radar_runner as rr  # noqa: E402
except Exception as e:  # noqa: BLE001
    print("❌ engine/radar_runner.py 를 불러오지 못했습니다:", e)
    sys.exit(1)


class NoCacheHandler(SimpleHTTPRequestHandler):
    """홈피가 항상 최신 data/ledger.json 을 읽도록 캐시 금지 헤더를 붙인다."""

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def log_message(self, fmt, *args):  # 콘솔 소음 줄이기
        return


def start_local_server(port: int):
    handler = lambda *a, **kw: NoCacheHandler(*a, directory=HERE, **kw)  # noqa: E731
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


def kst_now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def main(argv=None):
    ap = argparse.ArgumentParser(description="🛰️ 돈줄스캐너 PC 로컬 24시간 레이더 실행기 (0원 · 독립)")
    ap.add_argument("--interval-minutes", type=int, default=None, help="실행 간격(분). 없으면 원장 설정")
    ap.add_argument("--interval-seconds", type=int, default=None, help="실행 간격(초) — 3초 고속 버스트 ~ 21600초")
    ap.add_argument("--runs", type=int, default=0, help="가동 횟수 (0 = 24시간 무한 상시)")
    ap.add_argument("--port", type=int, default=8787, help="로컬 홈피 포트 (기본 8787)")
    ap.add_argument("--no-server", action="store_true", help="로컬 웹서버를 띄우지 않음")
    ap.add_argument("--no-browser", action="store_true", help="브라우저를 자동으로 열지 않음")
    ap.add_argument("--once", action="store_true", help="지금 1회만 실행하고 종료")
    ap.add_argument("--market", default=None, help="ALL / KR / US")
    ap.add_argument("--upper-pct", type=float, default=None, help="상단 목표 %%")
    ap.add_argument("--lower-pct", type=float, default=None, help="하단 기준 %% (음수)")
    ap.add_argument("--trail-pct", type=float, default=None, help="추적 정리 %%")
    ap.add_argument("--candidate-count", type=int, default=None, help="후보 수 / 최대 가상 포지션")
    ap.add_argument("--capital-krw", type=float, default=None, help="시작 자본금(원) — 기존 원장이면 차액만 반영")
    ap.add_argument("--order-mode", default=None, choices=["equal", "amount", "pct"], help="1회 매수 방식")
    ap.add_argument("--order-amount-krw", type=float, default=None, help="1회 매수 금액(원)")
    ap.add_argument("--order-pct", type=float, default=None, help="1회 매수 비중(%%)")
    ap.add_argument("--reset", action="store_true", help="원장 초기화(자동 백업 후)")
    args = ap.parse_args(argv)

    os.makedirs(DATA_DIR, exist_ok=True)

    if args.reset:
        bp = rr.backup_ledger(DATA_DIR, reason="before-reset")
        led = rr.fresh_ledger()
        led["reset_history"].append({"at": rr.iso_now(),
                                     "backup": os.path.relpath(bp, HERE) if bp else None})
        rr.save_json_atomic(rr.ledger_path(DATA_DIR), led)
        print("RESET 완료 · 백업:", bp or "없음")
        if args.once:
            return 0

    overrides = {}
    if args.market in ("ALL", "KR", "US"):
        overrides["market"] = args.market
    if args.upper_pct is not None: overrides["upper_pct"] = args.upper_pct
    if args.lower_pct is not None: overrides["lower_pct"] = args.lower_pct
    if args.trail_pct is not None: overrides["trail_pct"] = args.trail_pct
    if args.candidate_count is not None: overrides["candidate_count"] = args.candidate_count
    if args.capital_krw is not None: overrides["capital_krw"] = args.capital_krw
    if args.order_mode is not None: overrides["order_mode"] = args.order_mode
    if args.order_amount_krw is not None: overrides["order_amount_krw"] = args.order_amount_krw
    if args.order_pct is not None: overrides["order_pct"] = args.order_pct
    if args.interval_seconds is not None: overrides["interval_seconds"] = args.interval_seconds
    if args.interval_minutes is not None: overrides["interval_minutes"] = args.interval_minutes
    if overrides:
        _l = rr.load_ledger(DATA_DIR); rr.apply_overrides(_l, **overrides); rr.save_json_atomic(rr.ledger_path(DATA_DIR), _l)

    led = rr.load_ledger(DATA_DIR)
    if args.interval_seconds:
        interval_sec = max(2, int(args.interval_seconds))
    elif args.interval_minutes:
        interval_sec = max(60, int(args.interval_minutes) * 60)
    else:
        interval_sec = int(led["settings"].get("interval_seconds") or 300)
    interval_sec = max(2, interval_sec)
    target = max(0, int(args.runs))

    print("═" * 68)
    print("🛰️ 돈줄스캐너 독립 24시간 레이더 — PC 로컬 엔진")
    print("   · 독립 엔진 · 기존 앱·서버 영향 0% · 실돈 0원 · 출금 0건 · API 키 0건")
    print("   · 원장 파일: %s" % rr.ledger_path(DATA_DIR))
    st = led["settings"]
    print("   · 간격: %s · 가동 횟수: %s" % ((("%d초" % interval_sec) if interval_sec < 60 else ("%d분" % (interval_sec // 60))),
                                     "무한(24시간 상시)" if target == 0 else "%d회" % target))
    print("   · 시작 자본금: %s원 · 1회 매수: %s · 상단 +%s%% / 하단 %s%% / 추적 %s%% · 후보 %s" % (
        format(int(st.get("capital_krw") or 0), ","),
        ("자동 균등" if st.get("order_mode") == "equal" else
         ("%s원" % format(int(st.get("order_amount_krw") or 0), ",") if st.get("order_mode") == "amount"
          else "자본의 %s%%" % st.get("order_pct"))),
        st.get("upper_pct"), st.get("lower_pct"), st.get("trail_pct"), st.get("candidate_count")))
    print("═" * 68)

    url = None
    if not args.no_server:
        try:
            start_local_server(args.port)
            url = "http://127.0.0.1:%d/index.html" % args.port
            print("🌐 로컬 홈피: %s  (이 서버는 이 폴더의 data/ledger.json 을 그대로 보여 줍니다)" % url)
            if not args.no_browser:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
        except OSError as e:
            print("⚠️ 로컬 포트 %d 사용 불가(%s) — 서버 없이 엔진만 계속 실행합니다." % (args.port, e))
            url = None

    if not args.no_server and url:
        print("   💡 또는 인터넷 홈피를 열어 두어도 됩니다: https://wewinjps.github.io/donjul-radar-engine/")

    done = 0
    stopped = False
    try:
        while True:
            t0 = time.time()
            try:
                rec = None
                led, rec, snap = rr.run_engine_once(DATA_DIR, source="local-pc", overrides=None)
                eq = float((led.get("portfolio") or {}).get("equityKrw") or 0)
                pnl = float((led.get("portfolio") or {}).get("netPnlPct") or 0)
                bo = rr.backoff_remain_sec(led)
                bo_tx = (" · ⏳ 429 백오프 %ss 대기(캐시 사용)" % bo) if bo > 0 else ""
                print("[%s] RUN #%d · 신선도 %s · 스캔 %s · 후보 %s · 진입 %s · 청산 %s · 가상자산 %s원 (%+.2f%%) · 총 누적 %d회%s" % (
                    kst_now_str(), rec.get("run", 0), rec.get("data_freshness", "?"),
                    rec.get("scanCount", 0), rec.get("candidates", 0), rec.get("entered", 0),
                    rec.get("exited", 0), format(int(eq), ","), pnl, int(led.get("total_runs") or 0), bo_tx))
                if url:
                    print("           ↳ 로컬 홈피가 자동으로 새 원장을 표시합니다: %s" % url)
            except KeyboardInterrupt:
                raise
            except Exception as e:  # noqa: BLE001
                print("[%s] ⚠️ 실행 오류: %s — 다음 간격에 다시 시도합니다." % (kst_now_str(), e))

            done += 1
            if args.once or (target > 0 and done >= target):
                print("✅ 가동 완료 (%d회) — data/ledger.json 에 영구 누적 저장됨. 창을 닫아도 원장은 그대로입니다." % done)
                break

            wait_sec = interval_sec
            try:
                bo_sec = rr.backoff_remain_sec(rr.load_ledger(DATA_DIR))
                if bo_sec > wait_sec:
                    wait_sec = bo_sec   # 429 백오프 중이면 백오프가 끝날 때까지 대기(외부 호출 생략)
            except Exception:
                pass
            nxt = time.time() + wait_sec
            print("   ⏳ 다음 실행: %s (Ctrl+C 로 중지 · 원장은 그대로 보존)" %
                  time.strftime("%H:%M:%S", time.localtime(nxt)))
            while time.time() < nxt:
                time.sleep(min(30, max(1, nxt - time.time())))
    except KeyboardInterrupt:
        stopped = True
        print("\n⏸ 중지되었습니다 — data/ledger.json 의 누적 기록은 그대로 보존됩니다.")

    if not args.no_server and url and not stopped and args.once:
        print("   (홈피를 잠깐 보시려면 서버를 켜 두세요: python run_local_24h.py --runs 0 --no-browser)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
