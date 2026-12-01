import json, os
import pandas as pd

FILE, START, COST, LIMIT = "state.json", 10000.0, 0.0005, 0.10

def get_prices():
    import yfinance as yf
    p = yf.download("GC=F", period="2y", interval="1d")["Close"]["GC=F"].dropna()
    return p[p.index.date < pd.Timestamp.now(tz="UTC").date()]

def signals(p):
    m20, m50 = p.rolling(20).mean(), p.rolling(50).mean()
    v = p.pct_change().rolling(20).std()
    calm = (v <= v.rolling(252).median()) & ((p / m20 - 1).abs() <= 2 * v)
    s = pd.Series(0, index=p.index)
    s[calm & (p > m20) & (m20 > m50)] = 1
    s[calm & (p < m20) & (m20 < m50)] = -1
    return s

def load():
    if os.path.exists(FILE):
        with open(FILE) as f:
            return json.load(f)
    return {"cash": START, "side": 0, "units": 0.0, "entry": 0.0,
            "peak": START, "equity": START, "paused": False,
            "pending": None, "last_date": None, "trades": [], "history": []}

def value(s, price):
    return s["cash"] + s["side"] * s["units"] * (price - s["entry"])

def log_trade(s, day, action, price, fee):
    s["trades"].append({"date": day, "action": action,
                        "price": round(price, 2), "fee": round(fee, 2)})

def check_limit(s, price):
    eq = value(s, price)
    s["peak"] = max(s["peak"], eq)
    if eq <= s["peak"] * (1 - LIMIT):
        s["paused"] = True

def fill(s, day, target, price):
    if target == s["side"]:
        return
    if s["side"] != 0:  # close
        fee = s["units"] * price * COST
        s["cash"] = value(s, price) - fee
        log_trade(s, day, "CLOSE", price, fee)
        s.update(side=0, units=0.0, entry=0.0)
        check_limit(s, price)
    if target != 0 and not s["paused"]:  # open, no borrowing
        units = s["cash"] / (price * (1 + COST))
        fee = units * price * COST
        s["cash"] -= fee
        s.update(side=target, units=units, entry=price)
        log_trade(s, day, "BUY" if target == 1 else "SELL", price, fee)

def run(p):
    if len(p) < 272:
        raise ValueError("Not enough price data. Try again later.")
    s, sig = load(), signals(p)
    days = [str(d.date()) for d in p.index]
    if s["last_date"] is None:
        new = [len(p) - 1]  # first run: no backfill
    else:
        new = [i for i, d in enumerate(days) if d > s["last_date"]]
    for i in new:
        day, price = days[i], float(p.iloc[i])
        check_limit(s, price)
        if s["pending"] is not None:  # yesterday's decision
            fill(s, day, s["pending"], price)
        check_limit(s, price)
        s["pending"] = int(sig.iloc[i])
        s["equity"] = round(value(s, price), 2)
        s["last_date"] = day
        s["history"].append({"date": day, "price": round(price, 2),
            "signal": s["pending"], "position": s["side"],
            "equity": s["equity"], "paused": s["paused"],
            "logged_at": pd.Timestamp.now(tz="UTC").isoformat()})
    with open(FILE + ".tmp", "w") as f:
        json.dump(s, f, indent=2)
    os.replace(FILE + ".tmp", FILE)
    names = {1: "BUY", -1: "SELL", 0: "NO POSITION"}
    print("New days processed:", len(new))
    print("Data date:", s["last_date"])
    print("Virtual equity: $", s["equity"])
    print("Position now:", names[s["side"]])
    print("Target for next data day:", names[s["pending"]])
    print("New trades paused:", s["paused"])
    print("Total trade records:", len(s["trades"]))

if __name__ == "__main__":
    run(get_prices())
