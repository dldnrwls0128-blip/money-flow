#!/usr/bin/env python3
"""v3.0 하나의 기준: 월 1회 듀얼모멘텀 (bt20 후보A).
매월 마지막 거래일 종가에 판단 → 다음 거래일 시가에 매매.
점수 = 1·3·6·12개월(21·63·126·252거래일) 수익률 평균. 대상: KODEX 200(069500), TIGER 미국나스닥100(133690), 비교: KODEX 단기채권PLUS(214980).
더 높은 쪽을 100% 보유하려면: ① 점수 > 단기채 점수 ② 200일선 위(KODEX200은 ETF 자체, 나스닥은 나스닥100 지수 ^NDX)
③ KODEX200이면 시장 폭(leaders.json, 유동성 종목 중 60일선 위 비율) ≥ 45%. 아니면 단기채 100%.
입력은 공개 시세뿐(개인 정보 없음). 결과: signal.json
"""
import json, os, re, sys, time, datetime as dt, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KST = dt.timezone(dt.timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
ASSETS = {"k200": ("069500", "KODEX 200"), "nq": ("133690", "TIGER 미국나스닥100"), "bond": ("214980", "KODEX 단기채권PLUS")}
LB = [21, 63, 126, 252]
BR_TH = 45.0
# KRX 휴장일(주말 제외). 월말 점검일 계산에만 사용. 연말 12/31 휴장.
HOL = set("""20260101 20260216 20260217 20260218 20260302 20260501 20260505 20260525 20260603 20260817 20260924 20260925 20261005 20261009 20261225 20261231
20270101 20270208 20270209 20270301 20270505 20270513 20270816 20270914 20270915 20270916 20271004 20271011 20271227 20271231""".split())
ERR = []

def get(url, raw=False, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://m.stock.naver.com/"})
            with urllib.request.urlopen(req, timeout=20) as r:
                b = r.read(); return b if raw else json.loads(b.decode("utf-8"))
        except Exception as e:
            last = e; time.sleep(1.5 * (i + 1))
    ERR.append(f"{url.split('?')[0]}: {last}"); return None

def is_td(d):   # d: date
    return d.weekday() < 5 and d.strftime("%Y%m%d") not in HOL
def last_td_of_month(y, m):
    d = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    while not is_td(d): d -= dt.timedelta(days=1)
    return d
def next_td(d):
    d += dt.timedelta(days=1)
    while not is_td(d): d += dt.timedelta(days=1)
    return d

def naver(code, done_upto):
    end = dt.datetime.now(KST).strftime("%Y%m%d"); start = (dt.datetime.now(KST) - dt.timedelta(days=560)).strftime("%Y%m%d")
    raw = get(f"https://api.finance.naver.com/siseJson.naver?symbol={code}&requestType=1&startTime={start}&endTime={end}&timeframe=day", raw=True)
    rows = []
    if raw:
        for m in re.finditer(r'\["(\d{8})",\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', raw.decode("utf-8", "ignore")):
            if m.group(1) <= done_upto and float(m.group(5)) > 0: rows.append((m.group(1), float(m.group(5))))
    return rows

def ndx():
    y = get("https://query1.finance.yahoo.com/v8/finance/chart/%5ENDX?range=2y&interval=1d")
    try:
        r = y["chart"]["result"][0]; ts = r["timestamp"]; cl = r["indicators"]["quote"][0]["close"]
        out = []
        for t, c in zip(ts, cl):
            if c is None: continue
            d = dt.datetime.fromtimestamp(t, dt.timezone(dt.timedelta(hours=-5))).strftime("%Y%m%d")   # 미국 동부 날짜
            out.append((d, float(c)))
        return out
    except Exception as e:
        ERR.append(f"yahoo ^NDX: {e}"); return []

def score_at(rows, i):
    if i < max(LB): return None
    c = rows[i][1]
    return sum(c / rows[i - n][1] - 1 for n in LB) / len(LB) * 100
def ret_at(rows, i, n):
    return (rows[i][1] / rows[i - n][1] - 1) * 100 if i >= n else None

def evaluate(day, P, N, BRH):
    """day(YYYYMMDD) 종가 기준 판단. 미국 지수는 그 날짜 이전(한국 장 마감 전 확정된) 마지막 미국 종가."""
    out = {"date": day, "assets": {}}
    for k in ("k200", "nq", "bond"):
        rows = P[k]; idx = [i for i, r in enumerate(rows) if r[0] <= day]
        if not idx: return None
        i = idx[-1]
        out["assets"][k] = dict(code=ASSETS[k][0], name=ASSETS[k][1], date=rows[i][0], close=rows[i][1], score=score_at(rows, i),
                                r1=ret_at(rows, i, 21), r3=ret_at(rows, i, 63), r6=ret_at(rows, i, 126), r12=ret_at(rows, i, 252))
    # 200일선
    k = P["k200"]; i = [j for j, r in enumerate(k) if r[0] <= day][-1]
    ma = sum(r[1] for r in k[i - 199:i + 1]) / 200 if i >= 199 else None
    out["assets"]["k200"].update(ma200=ma, ma_src="KODEX 200 종가", above=(ma is not None and k[i][1] > ma), ma_px=k[i][1])
    nn = [j for j, r in enumerate(N) if r[0] < day]
    if nn and nn[-1] >= 199:
        j = nn[-1]; ma2 = sum(r[1] for r in N[j - 199:j + 1]) / 200
        out["assets"]["nq"].update(ma200=ma2, ma_src=f"나스닥100 지수 {N[j][0][4:6]}/{N[j][0][6:]} 종가", above=N[j][1] > ma2, ma_px=N[j][1])
    else:
        out["assets"]["nq"].update(ma200=None, ma_src="나스닥100 지수(못 받음)", above=None, ma_px=None)
    # 시장 폭: 그날 값, 없으면 그날 이전 가장 최근 값(날짜 함께 기록, 5거래일 넘게 오래되면 사용 안 함)
    bd = max([d for d in BRH if d <= day], default=None)
    if bd and sum(1 for r in k if bd < r[0] <= day) > 5: bd = None
    br = BRH.get(bd) if bd else None
    out["breadth"] = br; out["breadth_date"] = bd
    A = out["assets"]; bs = A["bond"]["score"]
    cand = [x for x in ("k200", "nq") if A[x]["score"] is not None]
    if not cand or bs is None: out["pick"] = None; return out
    best = max(cand, key=lambda x: A[x]["score"])
    conds = [["점수가 단기채보다 높음", A[best]["score"] > bs], ["200일선 위", A[best]["above"]]]
    if best == "k200": conds.append(["시장 폭 45% 이상", None if br is None else br >= BR_TH])
    ok = all(c[1] is True for c in conds)
    unknown = any(c[1] is None for c in conds)
    out.update(best=best, conds=conds, pick=(best if ok else ("unknown" if unknown else "bond")))
    return out

def sanity(P):
    """KODEX 200을 KOSPI200 지수(네이버 KPI200)와 비교: 하루 수익률 차이가 3% 넘게 나는 날이 최근 30일에 있으면 경고만 기록."""
    idx = dict(naver("KPI200", P["k200"][-1][0]))
    rows = [r for r in P["k200"] if r[0] in idx][-31:]
    for a, b in zip(rows, rows[1:]):
        g = (b[1] / a[1]) - (idx[b[0]] / idx[a[0]])
        if abs(g) > 0.03: ERR.append(f"KODEX200 vs KOSPI200 {b[0]} 하루 차이 {g*100:+.1f}%p")
    for k, r in P.items():
        if len(r) < 260: ERR.append(f"{k}: 일봉 {len(r)}개뿐(260 미만)")

def main():
    now = dt.datetime.now(KST); today = now.strftime("%Y%m%d")
    done_upto = today if (now.hour, now.minute) >= (15, 40) else (now.date() - dt.timedelta(days=1)).strftime("%Y%m%d")
    P = {k: naver(c, done_upto) for k, (c, _) in ASSETS.items()}
    N = ndx()
    BRH = {}
    try:
        L = json.load(open(os.path.join(ROOT, "cache", "leaders.json"), encoding="utf-8"))
        BRH = {d: v for d, v in (L.get("breadth", {}).get("hist") or [])}
        if L.get("asof") and L.get("breadth", {}).get("pct") is not None: BRH[L["asof"]] = L["breadth"]["pct"]
    except Exception as e:
        ERR.append(f"leaders.json: {e}")
    if not P["k200"]:
        print("signal: no data", ERR); sys.exit(0)
    sanity(P)
    last = P["k200"][-1][0]; ld = dt.date(int(last[:4]), int(last[4:6]), int(last[6:]))
    # 마지막으로 끝난 월말 점검일
    lc = last_td_of_month(ld.year, ld.month)
    if lc > ld:
        pm = (ld.replace(day=1) - dt.timedelta(days=1)); lc = last_td_of_month(pm.year, pm.month)
    trading = [r[0] for r in P["k200"]]
    lcs = lc.strftime("%Y%m%d")
    if lcs not in trading:   # 휴장 목록과 실제가 다르면 실제 거래일 기준으로 그 달 마지막 거래일
        m = [d for d in trading if d[:6] == lcs[:6]]; lcs = m[-1] if m else lcs
    nc = last_td_of_month(ld.year, ld.month)
    if nc.strftime("%Y%m%d") <= last:
        y, m = (ld.year + (ld.month == 12), ld.month % 12 + 1); nc = last_td_of_month(y, m)
    cur = evaluate(lcs, P, N, BRH)
    pre = evaluate(last, P, N, BRH)
    lcd = dt.date(int(lcs[:4]), int(lcs[4:6]), int(lcs[6:]))
    out = dict(version="3.1", rule="후보A 듀얼모멘텀(월 1회)", made=now.isoformat(timespec="seconds"), asof=last,
               check=dict(last=lcs, trade_from=next_td(lcd).strftime("%Y%m%d"), next=nc.strftime("%Y%m%d"), next_trade=next_td(nc).strftime("%Y%m%d"), is_check_day=(last == nc.strftime("%Y%m%d"))),
               holding=cur, preview=pre, br_th=BR_TH, errors=ERR,
               backtest=dict(period="2014-01-02~2026-11-27", cagr=23.4, mdd=-26, oos=35.0, train=16.8, trades=4.9, final_man=15057,
                             k200_cagr=10.8, k200_mdd=-51, rec1_cagr=20.2, rec1_mdd=-27))
    path = os.path.join(ROOT, "signal.json")
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    new = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    open(path, "w", encoding="utf-8").write(new)
    h, p = cur or {}, pre or {}
    print("signal ok asof", last, "last check", lcs, "->", h.get("pick"), "| preview", p.get("pick"), "| next", out["check"]["next"], "errors", ERR)

if __name__ == "__main__":
    main()
