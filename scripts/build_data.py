"""Build data/*.json for the site: prices, the biggest moves, and why they happened.

For each asset and time range this finds the sharpest moves, searches Google News
for that date in the direction of the move ("Nvidia stock jumps..."), scores the
headlines, and keeps only ones that look like an explanation.
Runs in GitHub Actions. Standard library only.

Usage: build_data.py assets.json data/ [previous-data-dir]
"""
import calendar, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

DAY = 86400
MAX_SEARCHES = 90      # Google News searches per run; it throttles if pushed harder
PAUSE = 4              # seconds between searches
UA = {"User-Agent": "Mozilla/5.0 (dt)"}
BAR = {"1d": DAY, "1wk": 7 * DAY, "1mo": 31 * DAY}
RANGES = ["1d", "1w", "1m", "3m", "1y", "5y", "all"]
NEWS_START = datetime(2006, 1, 1, tzinfo=timezone.utc).timestamp()  # little coverage before this

# ---------- picking good headlines ----------
UP = (r"jump\w*|surg\w+|soar\w*|ris(?:es|e|ing)|rose|rall(?:y|ies|ied|ying)|climb\w*|gain\w*|spik\w+|"
      r"rebound\w*|skyrocket\w*|pop(?:s|ped)?|advanc(?:es|ed)|record high|all-time high|higher|up")
DOWN = (r"fall\w*|fell|drop\w*|plung\w+|slid\w*|tumbl\w+|sink\w*|sank|crash\w*|slump\w*|declin\w+|"
        r"los(?:es|ing|ses|s)|plummet\w*|dip(?:s|ped)?|retreat\w*|sell-?off|tank(?:s|ed)|lower|down")
DIRECTION = re.compile(rf"\b(?:(?P<up>{UP})|(?P<down>{DOWN}))\b", re.I)
CAUSE = re.compile(r"\b(as|after|on|amid|following|because|due to|over|thanks to|ahead of|why|driven by|fuel(?:s|ed))\b", re.I)
JUNK = re.compile(
    r"prediction|predict|forecast|if you(?:'d|’d)? (?:had )?invest|\$[\d,]+ invested|should you|time to buy|a buy\b|"
    r"buy (?:now|before|right now)|better buy|best .*stocks?|stocks? to (?:buy|watch)|price target history|"
    r"price (?:today|update|analysis)|live price|current price|stock quote|price chart|"
    r"could .*(?:reach|hit|soar|fall|be worth)|(?:will|by|in) (?:the end of )?20[2-4]\d\b.*\bworth|"
    r"risk rises|drops? (?:its |the )?(?:appeal|lawsuit|suit|case|plans?|support|bid|charges)|i(?:'|’)m (?:still )?buying|take profits|"
    r"open interest|owners should|what to (?:watch|know|expect)|\bvs\.? |millionaire|how much you|members of congress|company profile", re.I)
OTHER_PERIOD = re.compile(r"\b(this year|for the year|year to date|(?:in|ahead of) 20\d\d|from (?:its )?peak|in a (?:week|month|year)|past (?:week|month|year))\b", re.I)
GOOD_SOURCES = re.compile(r"reuters|bloomberg|cnbc|barron|marketwatch|wsj|wall street journal|financial times|"
                          r"associated press|yahoo finance|investor's business daily|investopedia|coindesk|the block|"
                          r"kitco|axios|business insider|globe and mail|cnn|new york times", re.I)


def find_move(title, mentions):
    """(asset match, direction match) or None. The direction word must come soon after
    the asset's name, so "Zcash jumps as Bitcoin weakness persists" isn't about Bitcoin."""
    for m in re.finditer(r"\b(?:" + "|".join(map(re.escape, mentions)) + r")(?:\b|s\b)", title, re.I):
        hit = DIRECTION.search(title, m.end(), m.end() + 45)
        if hit:
            return m, hit
    return None


def headline_direction(title, mentions):
    """+1 or -1 for what the headline says the asset did, None if it doesn't say."""
    found = find_move(title, mentions)
    return found and (1 if found[1].group("up") else -1)


def gives_cause(title, mentions):
    found = find_move(title, mentions)
    return bool(found and CAUSE.search(title, found[1].end()))


def score(title, source, mentions, chg):
    """How well a headline explains a move. 0 or less means don't show it."""
    if JUNK.search(title) or headline_direction(title, mentions) != (1 if chg >= 0 else -1):
        return 0
    if OTHER_PERIOD.search(title) and not re.search(r"\btoday\b", title, re.I):
        return 0
    pcts = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s?%", title)]
    if pcts and min(pcts) > abs(chg) * 3 + 3:   # describes a much bigger move than this one
        return 0
    s = 3
    if gives_cause(title, mentions):
        s += 3
    if find_move(title, mentions)[0].start() <= 12:   # the asset is the subject
        s += 2
    if GOOD_SOURCES.search(source or ""):
        s += 1
    if any(abs(p - abs(chg)) <= max(1.0, abs(chg) * 0.15) for p in pcts):
        s += 2
    return s


def other_day(title, t):
    """True if the headline names a specific day that isn't the day of the move."""
    d = datetime.fromtimestamp(t, timezone.utc)
    named = re.findall(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.? (\d{1,2})\b(?!:)", title, re.I)
    return bool(named) and not any(m[:3].lower() == d.strftime("%b").lower() and int(n) == d.day for m, n in named)


def pick(items, mentions, chg, n=2):
    scored = [(score(i["h"], i["s"], mentions, chg), i) for i in items]
    scored = sorted((x for x in scored if x[0] > 0), key=lambda x: -x[0])
    # "why" = the headline gives a cause; otherwise it only reports the move
    return [dict(i, why=gives_cause(i["h"], mentions)) for _, i in scored[:n]]


# ---------- fetching ----------
class RateLimited(Exception):
    pass


def get(url, tries=3):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return r.read()
        except Exception as e:
            limited = isinstance(e, urllib.error.HTTPError) and e.code in (429, 503)
            if attempt == tries - 1:
                raise RateLimited() if limited else e
        time.sleep(2 + attempt * 4)


def closes(ysym, rng, interval, extended=False):
    """[(time, close, high, low)], previous close"""
    q = urllib.parse.urlencode({"range": rng, "interval": interval, "includePrePost": str(extended).lower()})
    res = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ysym)}?{q}"))
    res = res["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    cl = q.get("close") or []
    rows = [(t, c, max(h or c, c), min(l or c, c)) for t, c, h, l in
            zip(res.get("timestamp") or [], cl, q.get("high") or cl, q.get("low") or cl) if c and c > 0]
    time.sleep(0.2)
    if not rows and not extended and interval.endswith("m"):
        # Yahoo sometimes returns no intraday prices for gold and silver futures
        # to GitHub's servers unless extended hours are included
        rows, _ = closes(ysym, rng, interval, True)
        print(f"{ysym} {rng}/{interval}: retried with extended hours, got {len(rows)}", file=sys.stderr)
    return rows, res["meta"].get("chartPreviousClose")


def search_news(query, chg, start, end):
    words = "jumps OR surges OR soars OR rises OR rallies" if chg >= 0 else "falls OR drops OR plunges OR slides OR tumbles"
    q = f"{query} ({words}) after:{start - timedelta(days=1)} before:{end + timedelta(days=1)}"
    root = ET.fromstring(get("https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"})))
    out, seen = [], set()
    for it in root.iter("item"):
        title, link = (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip()
        src = (it.findtext("source") or "").strip()
        try:
            when = parsedate_to_datetime(it.findtext("pubDate"))
        except Exception:
            continue
        if not start <= when.date() <= end or not link.startswith("https://"):
            continue
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        key = title.lower()[:60]
        if title and key not in seen:
            seen.add(key)
            out.append({"h": title, "s": src, "u": link, "t": int(when.timestamp())})
    return out


# ---------- finding moves ----------
def pct(a, b):
    return round((b / a - 1) * 100, 2)


def months_ago(now, n):
    d = datetime.fromtimestamp(now, timezone.utc)
    y, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    m += 1
    return int(d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1])).timestamp())


def biggest(bars, net, n=3):
    """The n sharpest bar-to-bar moves, oldest first. At least one goes the same
    way as the whole range, so an overall rise is never explained only by falls."""
    moves = [{"t": bars[i][0], "chg": pct(bars[i - 1][1], bars[i][1])} for i in range(1, len(bars))]
    moves = sorted((m for m in moves if m["chg"]), key=lambda m: -abs(m["chg"]))
    top = moves[:n]
    same = [m for m in moves if m["chg"] * net > 0]
    if top and same and not any(m["chg"] * net > 0 for m in top):
        top[-1] = same[0]
    return sorted(top, key=lambda m: m["t"])


def since(bars, start):
    """Bars from start on, plus the one before it as the starting price."""
    i = next((i for i, b in enumerate(bars) if b[0] >= start), None)
    return [] if i is None else bars[max(i - 1, 0):]


def news_window(t, bar):
    d = datetime.fromtimestamp(t, timezone.utc).date()
    if bar == "1d":
        return d - timedelta(days=1), d + timedelta(days=1)
    if bar == "1wk":
        return d, d + timedelta(days=7)
    return d.replace(day=1), d.replace(day=calendar.monthrange(d.year, d.month)[1]) + timedelta(days=2)


def market_move(bench, t, bar):
    """The benchmark's change over the same bar."""
    limit = {"1d": 0.7, "1wk": 3, "1mo": 10}[bar] * DAY
    best = min(range(1, len(bench)), key=lambda i: abs(bench[i][0] - t), default=None)
    if best is None or abs(bench[best][0] - t) > limit:
        return None
    return pct(bench[best - 1][1], bench[best][1])


def sharpest_swing(rows):
    """Largest move over about 30 minutes, or between two points if they're further apart."""
    if len(rows) < 2:
        return None
    gaps = sorted(b[0] - a[0] for a, b in zip(rows, rows[1:]))
    bars = max(1, round(1800 / max(gaps[len(gaps) // 2], 60)))   # typical gap; the last point can be a partial one
    if len(rows) <= bars:
        return None
    i = max(range(bars, len(rows)), key=lambda i: abs(rows[i][1] / rows[i - bars][1] - 1))
    return {"i": i, "from": rows[i - bars][0], "to": rows[i][0], "chg": pct(rows[i - bars][1], rows[i][1])}


def trim(x):
    return float(f"{x:.6g}")


def series(rows):
    """Chart points, plus the highest and lowest prices traded and when."""
    hi = max(rows, key=lambda r: r[2] if len(r) > 2 else r[1])
    lo = min(rows, key=lambda r: r[3] if len(r) > 2 else r[1])
    return {"t": [r[0] for r in rows], "p": [trim(r[1]) for r in rows],
            "hi": trim(hi[2] if len(hi) > 2 else hi[1]), "hiT": hi[0],
            "lo": trim(lo[3] if len(lo) > 2 else lo[1]), "loT": lo[0]}


def build_prices(a, bench, now):
    """Everything except headlines."""
    y, crypto = a["yahoo"], a["kind"] == "crypto"
    m5, prev = closes(y, "2d" if crypto else "1d", "5m")
    if crypto:
        m5 = since(m5, now - DAY)
        prev = m5[0][1]
    m15, _ = closes(y, "5d", "15m")
    hourly, _ = closes(y, "1mo", "60m")
    daily, _ = closes(y, "2y", "1d")
    weekly, _ = closes(y, "5y", "1wk")
    monthly, _ = closes(y, "max", "1mo")
    if not m15 and hourly:
        m15 = [x for x in hourly if x[0] >= hourly[-1][0] - 7 * DAY]
    if not m5 and m15:   # no 5-minute prices: use the last 23 hours of slower ones
        m5 = [x for x in m15 if x[0] >= m15[-1][0] - 23 * 3600]
        prev = m5[0][1]
    if len(daily) < 2:
        raise ValueError("no prices")
    if not m5:           # daily prices only
        m5, prev = daily[-2:], daily[-2][1]
    if not m15:
        m15 = daily[-6:]
    price, first = m5[-1][1], monthly[0][0] if monthly else daily[0][0]

    plan = {
        "1w": (m15, since(daily, m15[0][0] - DAY / 2) if m15 else [], "1d"),
        "1m": (hourly, since(daily, months_ago(now, 1)), "1d"),
        "3m": (since(daily, months_ago(now, 3)),) * 2 + ("1d",),
        "1y": (since(daily, months_ago(now, 12)),) * 2 + ("1d",),
        "5y": (weekly, weekly, "1wk"),
        "all": (monthly, monthly, "1mo"),
    }
    out = {"1d": dict(series(m5), base=trim(prev or m5[0][1]), chg=pct(prev or m5[0][1], price),
                      swing=sharpest_swing(m5))}
    mv = {"t": daily[-1][0], "bar": "1d", "chg": out["1d"]["chg"]}
    if bench.get("1d"):
        mv["mkt"] = market_move(bench["1d"], mv["t"], "1d")
    out["1d"]["moves"] = [mv]
    for key, (rows, bars, bar) in plan.items():
        if len(rows) < 2:
            continue
        r = dict(series(rows), base=trim(rows[0][1]), chg=pct(rows[0][1], price))
        r["moves"] = biggest(bars, r["chg"])
        for m in r["moves"]:
            m["bar"] = bar
            end = m["t"] + (BAR[bar] * 0.9 if bar == "1d" else 0)
            m["i"] = max((i for i, x in enumerate(rows) if x[0] <= end), default=len(rows) - 1)
            if bench.get(bar):
                m["mkt"] = market_move(bench[bar], m["t"], bar)
        out[key] = r
    return {"ticker": a["ticker"], "price": trim(price), "at": m5[-1][0], "first": first, "ranges": out}


# ---------- headlines, within a budget ----------
class News:
    def __init__(self, cache, now, budget=MAX_SEARCHES):
        self.cache, self.used, self.now, self.left = cache, {}, now, budget

    def explain(self, a, m):
        """Headlines for one move, or None if not looked up yet."""
        if m["t"] < NEWS_START:
            return []
        day = datetime.fromtimestamp(m["t"], timezone.utc).date()
        key = f'{a["ticker"]}|{m["bar"]}|{day}|{"up" if m["chg"] >= 0 else "down"}'
        hit = self.used.get(key) or self.cache.get(key)
        if hit:   # apply the current headline rules to saved ones too
            kept = [n for n in hit["news"] if score(n["h"], n["s"], a["mentions"], m["chg"]) > 0
                    and not (m["bar"] == "1d" and other_day(n["h"], m["t"]))]
            hit = dict(hit, news=kept) if len(kept) == len(hit["news"]) or kept else None
        age = self.now - m["t"] - (0 if m["bar"] == "1d" else BAR[m["bar"]])
        # today's story is still developing; older ones settle after a few days
        ttl = 2 * 3600 if age < 1.5 * DAY else 12 * 3600 if age < 4 * DAY else None
        stale = hit and ttl and self.now - hit["at"] > ttl or hit and not ttl and not hit.get("final")
        if (not hit or stale) and self.left > 0:
            self.left -= 1
            try:
                start, end = news_window(m["t"], m["bar"])
                items = search_news(a["search"], m["chg"], start, end)
                if m["bar"] == "1d":
                    items = [i for i in items if not other_day(i["h"], m["t"])]
                hit = {"at": self.now, "final": ttl is None, "news": pick(items, a["mentions"], m["chg"])}
                time.sleep(PAUSE)
            except RateLimited:
                self.left = 0
                print("Google News asked us to slow down; the rest fills in next run", file=sys.stderr)
            except Exception as e:
                print(f"news failed {key}: {e}", file=sys.stderr)
        if hit:
            self.used[key] = hit
        return hit["news"] if hit else None


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def main(assets_path, out_dir, prev_dir=None):
    now = int(time.time())
    assets = load(assets_path, None)
    if not assets:
        sys.exit("assets.json is missing or isn't valid JSON")
    os.makedirs(out_dir, exist_ok=True)

    def prev(name, default=None):
        return load(os.path.join(prev_dir, name), default) if prev_dir else default

    bench = {}
    for kind, sym in (("stock", "QQQ"), ("crypto", "BTC-USD")):
        try:
            bench[kind] = {b: closes(sym, r, b)[0] for b, r in (("1d", "2y"), ("1wk", "5y"), ("1mo", "max"))}
        except Exception as e:
            print(f"benchmark {sym} failed: {e}", file=sys.stderr)

    docs, failed = {}, []
    for a in assets:
        own = a["yahoo"] in ("QQQ", "BTC-USD")
        try:
            docs[a["ticker"]] = build_prices(a, {} if own else bench.get(a["kind"], {}), now)
        except Exception as e:
            failed.append(a["ticker"])
            print(f'FAILED {a["ticker"]}: {e}', file=sys.stderr)
    if len(failed) > len(assets) / 2:
        sys.exit(f"Too many price failures ({len(failed)}/{len(assets)}); keeping the current site")

    # Short ranges first for every asset, so the budget goes to what's moving now
    news = News(prev("cache.json", {}), now)
    for key in RANGES:
        for a in assets:
            for m in docs.get(a["ticker"], {}).get("ranges", {}).get(key, {}).get("moves", []):
                m["news"] = news.explain(a, m)

    for a in assets:
        t = a["ticker"]
        doc = docs.get(t) or prev(f"{t}.json")  # a failed asset keeps its last good data
        if doc:
            with open(os.path.join(out_dir, f"{t}.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    for name, d in (("cache.json", news.used), ("status.json", {"updated": now, "failed": failed})):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            json.dump(d, f, separators=(",", ":"), ensure_ascii=False)
    print(f"{len(docs)} assets, {len(failed)} failed, {MAX_SEARCHES - news.left} searches")


if __name__ == "__main__":
    main(*sys.argv[1:4])
