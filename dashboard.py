"""Valtrix — a local, read-only view until the seller confirms an action."""
import os
from pathlib import Path

import streamlit as st

import config
import credits
import db
import pricing
from dashboard_forms import add_product, edit_product, run_check, search_panel

key = os.getenv("OLOSTEP_API_KEY", "").strip()
st.write("Olostep API key configured:", bool(key))

ROOT = Path(__file__).parent


def channels():
    """Only pass field names and switches to the browser, never credentials."""
    import notifier
    return [
        ["Telegram", config.TELEGRAM_ENABLED, notifier.telegram_issues()],
        ["Email · SMTP", config.SMTP_ENABLED, notifier.email_issues()],
        ["Dashboard", True, []],
    ]


REASONS = {
    "protect": "Matching this competitor would put your margin below the minimum.",
    "keep": "Your current price is competitive and meets your minimum margin.",
    "restore": "Raise your price to restore your minimum margin.",
    "compete": "You can lower your price and still meet your minimum margin.",
}


def snapshot(pid=None):
    with db.database(config.DB_FILE) as conn:
        db.init_db(conn)
        prefs, rules = db.workspace(conn), db.rules(conn)
        products, archived, brands = {}, [], {}
        direct, feed = db.direct_ids(conn), []
        for row in db.get_products(conn):
            key = row["id"]
            state = prefs.get(key, {}).get("state", "active")
            if state == "removed":
                archived.append(dict(id=key, title=row["title"]))
                continue
            listings = []
            for seller in db.get_competitors(conn, key):
                history = [dict(h) for h in db.get_price_history(conn, seller["id"])]
                listings.append(dict(seller, history=history))
                brand = (seller["brand"] or "").strip()
                if brand.casefold() not in {"", "no brand", "unbranded", "generic", "unknown", "n/a"}:
                    brands[brand.casefold()] = brand
            prices = [s["history"][-1]["price_pkr"] for s in listings
                      if s["history"] and s["history"][-1]["in_stock"] == 1]
            newest = max((s["history"][-1] for s in listings if s["history"]),
                         key=lambda h:h["scraped_at"], default={})
            products[key] = dict(row, state=state, listings=listings, low=min(prices, default=None),
                                 direct=key in direct, checked=newest.get("scraped_at"),
                                 current=newest.get("price_pkr") if key in direct else row["price_pkr"],
                                 count=len(listings), site=listings[0]["site"] if key in direct and listings else None)
            by_id = {a["id"]: a["status"] for a in db.product_alerts(conn, key, limit=-1)}
            for entry in db.activity(conn, key):
                if entry["status"] in ("saved", "DROP") and entry["previous"] and entry["previous"] != entry["current"]:
                    feed.append(dict(entry, product=key, title=row["title"],
                                     outcome=by_id.get(entry["alert_id"], entry["delivery"] or "dashboard")))
        product = products.get(pid) or next(iter(products.values()), None)
        sellers, alerts, logs = [], [], []
        if product:
            sellers = product["listings"]
            logs = db.activity(conn, product["id"])
            details = {r["alert_id"]: r for r in logs if r["alert_id"]}
            for row in db.product_alerts(conn, product["id"], limit=-1):
                alert = dict(row)
                alert.pop("message")
                info = details.get(row["id"], {})
                alert.update(previous=info.get("previous"), suggested=info.get("suggested"),
                             explanation=REASONS.get(info.get("reason")))
                alerts.append(alert)
    lowest = product and product["low"]
    ceiling = suggestion = reason = token = None
    if product and product["min_margin_pct"] is not None:
        margin = product["min_margin_pct"]
        ceiling = pricing.maximum_cost(product["price_pkr"], margin)
        if product["cost_price"] is not None and lowest:
            decision = pricing.suggest_price(product["price_pkr"], product["cost_price"], margin, [lowest])
            token = str((product["price_pkr"], product["cost_price"], margin, lowest, decision.suggested))
            suggestion = decision.suggested
            reason = f"{REASONS[decision.reason]} Estimated margin at this price is {decision.margin_pct}%."
    sites = {"daraz.pk": "Daraz", "olx.com.pk": "OLX", "zellbury.com": "Zellbury"}
    return dict(products=[{k:v for k,v in item.items() if k != "listings"} for item in products.values()],
                product={k:v for k,v in product.items() if k != "listings"} if product else None,
                feed=sorted(feed, key=lambda x:x["id"], reverse=True),

                archived=archived, brands=list(brands.values()), logs=logs,
                sites={k:sites.get(k,k) for k in config.SEARCH_DOMAINS},
                sellers=sellers, alerts=alerts, lowest=lowest, token=token,
                ignored=bool(token and prefs.get(product["id"], {}).get("ignored")==token),
                ceiling=ceiling, suggestion=suggestion, reason=reason, zone=config.MONITOR_ZONE,
                channels=channels(), spent=credits.lifetime_total(), budget=config.CREDIT_BUDGET,
                **rules, claude=bool(config.ANTHROPIC_API_KEY),
                olostep=bool(os.getenv("OLOSTEP_API_KEY")))


@st.dialog("Review competing listings", width="large")
def discover(product):
    st.caption("Step 2 of 3 · Keep only matching listings. Unchecked listings are excluded.")
    search_panel(product, guided=True)


@st.dialog("Confirm alert settings")
def finish():
    st.caption("Step 3 of 3 · Your approved listings are saved.")
    st.write("Dashboard alerts are on.")
    for label, enabled, issues in channels()[:2]:
        if enabled and not issues:
            st.write(label.split(" ·")[0] + " alerts configured.")
    if st.button("Finish setup"):
        st.session_state.pop("guide", None)
        st.rerun()


@st.dialog("Alert rules")
def preferences(data):
    with st.form("rules"):
        threshold = st.number_input("Price drop threshold (%)", 0.01, 100., float(data["threshold"]))
        cap = st.number_input("Maximum competitors per approval", 1, config.MAX_COMPETITORS, data["cap"])
        clock = st.text_input("Daily time in Pakistan (HH:MM)", data["clock"])
        st.caption("The time applies on the next scheduler start. Saving does not start it.")
        if st.form_submit_button("Save rules"):
            import daily
            try:
                daily.daily_trigger(clock)
            except ValueError:
                st.error("Enter a valid 24-hour time.")
                return
            with db.database(config.DB_FILE) as conn:
                db.save_rules(conn, threshold, clock, cap)
            st.rerun()


@st.dialog("Confirm product update")
def update(item, action, token):
    st.text(item["title"])
    if action == "apply":
        current = snapshot(item["id"])
        if current["token"] != token or not current["suggestion"]:
            st.warning("Pricing has changed. Reload before applying a suggestion.")
            return
        st.write(f"Save Rs. {current['suggestion']:,} locally? This does not change your marketplace listing.")
    else:
        st.write("Remove from tracking? History is preserved. Restore it from Settings.")
    if st.button("Apply local price" if action == "apply" else "Remove from watching"):
        with db.database(config.DB_FILE) as conn:
            if action == "apply":
                db.update_settings(conn, item["id"], current["suggestion"], item["cost_price"], item["min_margin_pct"])
            else:
                db.set_state(conn, item["id"], "removed")
        st.rerun()



@st.dialog("Check competitor prices")
def confirm(product, count):
    st.text(product["title"])
    st.write(f"Check {count} approved listings. Estimated {count} Olostep credits before caching. "
             "Enabled channels can send alerts for price increases and decreases.")
    if st.button("Run check now", type="primary"):
        run_check(config.DB_FILE, False, product["id"])


def main():
    st.set_page_config(page_title="Valtrix · Price Monitor", page_icon="📒", layout="wide")
    st.html("""<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap"><style>
        header[data-testid="stHeader"],#MainMenu,footer{display:none}
        .stMainBlockContainer{max-width:none!important;padding:0!important}
        .stMainBlockContainer > div > div{gap:0}
        </style>""")
    view = st.components.v2.component("pricebound", html='<div id="app"></div>',
        css=(ROOT / "dashboard.css").read_text(encoding="utf-8-sig"),
        js=(ROOT / "dashboard.js").read_text(encoding="utf-8-sig"))
    data = snapshot(st.session_state.pop("next_product", st.session_state.get("chosen")))
    product = data["product"]
    st.session_state.chosen = product and product["id"]
    if note := st.session_state.pop("check_note", None):
        summary, checks, usage = note
        data["notice"] = [summary, usage] + [f"{item.seller} · {item.status}" for item in checks]
    result = view(data=data, key="ledger", on_action_change=lambda: None)
    action = result.action
    guide = st.session_state.pop("guide", None)
    if guide == "review" and product:
        discover(product)
    elif guide == "finish":
        finish()
    elif action == "rules":
        preferences(data)
    elif action == "add":
        add_product(config.DB_FILE, False, guided=True)
    elif isinstance(action, int) and action in {p["id"] for p in data["products"]}:
        st.session_state.chosen = action
        st.rerun()
    elif isinstance(action, dict):
        op = action.get("op")
        all_items = data["archived"] if op == "restore" else data["products"]
        item = next((q for q in all_items if q["id"] == action.get("id")), None)
        if not item:
            return
        if op in ("remove", "apply"):
            update(item, op, action.get("token"))
        elif op in ("pause", "resume", "restore", "ignore", "show"):
            if op in ("ignore", "show") and item["id"] != product["id"]:
                return
            status = item["state"] if op in ("ignore", "show") else "paused" if op=="pause" else "active"
            with db.database(config.DB_FILE) as conn:
                db.set_state(conn, item["id"], status, data["token"] if op == "ignore" else None)
            st.rerun()
    elif product:
        if action == "edit" and not product["direct"]:
            edit_product(config.DB_FILE, product)
        elif action == "find" and not product["direct"]:
            discover(product)
        elif action == "check" and data["sellers"] and product["state"] == "active":
            confirm(product, len(data["sellers"]))



if __name__ == "__main__":
    main()







