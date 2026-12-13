"""Seller dashboard. Launch with python -m streamlit run replay.py."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import altair as alt
import streamlit as st

import config
import credits
import daily
import db
import demo
import monitor
import pricing
from tools import finder
from tools.matching import Product

st.set_page_config(page_title="Valtrix", page_icon=":material/monitoring:", layout="wide")
PKT = ZoneInfo(config.MONITOR_ZONE)
COLORS = ["#078362", "#6555C5", "#D58022", "#BD406C", "#237CA6"]


from dashboard_forms import add_product, edit_product, search_panel, run_check, database_path, local_time, money


def chart(product, sellers, histories, days):
    points = []
    labels = []
    last = max((local_time(h[-1]["scraped_at"]) for h in histories if h), default=None)
    if not last:
        st.caption("Run a check to start collecting price history.")
        return
    for seller, history in zip(sellers, histories):
        label = seller["seller"] or seller["site"]
        if label in labels:
            label += f" #{seller['id']}"
        labels.append(label)
        for entry in history:
            at = local_time(entry["scraped_at"])
            if (last.date() - at.date()).days < days:
                points.append({"Seller": label, "PKR": entry["price_pkr"],
                               "Date": at.strftime("%Y-%m-%dT%H:%M:%S"),
                               "Time": at.strftime("%d %b, %H:%M PKT")})
    axis = alt.Axis(format="%d %b" if len({p["Date"][:10] for p in points}) > 1 else "%H:%M",
                    tickCount=6, grid=False, labelOverlap=True)
    base = alt.Chart(alt.Data(values=points)).encode(
        x=alt.X("Date:T", title=None, axis=axis),
        y=alt.Y("PKR:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(tickCount=5, format=",.0f")),
        color=alt.Color("Seller:N", scale=alt.Scale(domain=labels, range=COLORS[:len(labels)]),
                        legend=alt.Legend(title=None, orient="bottom", symbolType="circle")),
        tooltip=["Seller:N", "Time:N", alt.Tooltip("PKR:Q", format=",")])
    rule = alt.Chart(alt.Data(values=[{"PKR": product["price_pkr"]}])).mark_rule(
        color="#637A73", strokeDash=[5, 5]).encode(y="PKR:Q")
    line = base.mark_line(strokeWidth=2.6, point=alt.OverlayMarkDef(size=35, filled=True))
    figure = (rule + line).properties(height=208).configure_view(stroke=None).configure_axis(
        domain=False, ticks=False, gridColor="#E8EEEC", labelColor="#647570", labelPadding=8
    ).configure_legend(labelColor="#304E45", labelFontSize=12, symbolSize=90)
    st.altair_chart(figure, width="stretch")


def recommendation(product, lowest):
    cost, margin = product["cost_price"], product["min_margin_pct"]
    d = None
    if cost is None and margin is not None:
        ceiling = pricing.maximum_cost(product["price_pkr"], margin)
        reason = (f"At {money(product['price_pkr'])}, a {margin:g}% gross margin allows a cost of "
                  f"up to {money(ceiling)}. Enter your actual cost in Edit pricing to get a suggestion.")
    elif margin is None:
        reason = "Add the minimum gross margin in Edit pricing."
    elif lowest is None:
        reason = "A confirmed in-stock price is needed to make a comparison."
    else:
        d = pricing.suggest_price(product["price_pkr"], cost, margin, [lowest])
        reason = pricing.template(d)
    action = {"keep": "Hold price", "protect": "Protect margin", "restore": "Restore margin",
              "compete": "Match the market"}.get(d.reason if d else "", "Pending")
    floor = money(d.floor) if d else "—"
    actual = f"{d.margin_pct}%" if d else "—"
    st.html(f"""<section class="advice"><div class="eyebrow">✧ &nbsp; PRICE RECOMMENDATION</div>
      <div class="target">{money(d.suggested) if d else 'Pending'}</div>
      <div class="pill">{action}</div><p>{escape(reason)}</p>
      <div class="facts"><div>Price floor<b>{floor}</b></div>
      <div>Gross margin<b>{actual}</b></div></div></section>""")


def table(sellers, histories, offline):
    body = ""
    for index, (seller, history) in enumerate(zip(sellers, histories)):
        latest = history[-1] if history else None
        value = latest["price_pkr"] if latest else None
        diff = value - history[-2]["price_pkr"] if len(history) > 1 else None
        change = f"{diff:+,}" if diff else ("0" if diff == 0 else "—")
        stock = {1: "In stock", 0: "Sold out", None: "Unknown"}[latest["in_stock"] if latest else None]
        when = local_time(latest["scraped_at"]).strftime("%d %b, %H:%M") if latest else "—"
        name = escape(seller["seller"] or seller["title"] or seller["site"])
        if not offline and finder.product_link(seller["url"]):
            name = f'<a href="{escape(seller["url"])}" target="_blank" rel="noopener">{name} ↗</a>'
        body += f"""<tr><td><i style="background:{COLORS[index % len(COLORS)]}"></i>{name}</td>
            <td>{escape(seller['site'])}</td><td><b>{money(value)}</b></td>
            <td>{change}</td><td>{stock}</td><td>{when}</td></tr>"""
    st.html(f"""<div class="sheet"><table><thead><tr><th>Seller</th><th>Site</th><th>Price</th>
        <th>Δ PKR</th><th>Stock</th><th>Checked · PKT</th></tr></thead><tbody>{body}</tbody></table></div>""")


def main():
    config.setup_logging()
    st.html(Path(__file__).with_name("replay.css"))
    left, middle, right = st.columns([4, 2.15, 2.05], vertical_alignment="center")
    left.html('<div class="brand"><span>↗</span>Valtrix</div>')
    mode = middle.segmented_control("Data source", ["Demo", "Live"], default="Demo",
                                    label_visibility="collapsed", width="stretch")
    offline = mode != "Live"
    path = database_path(offline)
    with db.database(path) as conn:
        db.init_db(conn)
        if offline and not db.get_products(conn):
            demo.seed(conn)
        products = {p["id"]: p for p in db.get_products(conn)}
    if right.button("Add product", icon=":material/add:", width="stretch"):
        add_product(path, offline)
    st.html('<div class="divider"></div>')
    if offline:
        badge = '<span class="badge">DEMO</span> Synthetic data · No credits or messages'
    else:
        badge = '<span class="badge live">LIVE</span> Saved observations · Check now to refresh'
    top, remaining = st.columns([3, 2])
    top.html(f'<div class="sub">{badge}</div>')
    spent = credits.lifetime_total()
    remaining.html(f'<div class="budget">Olostep credits used &nbsp; <b>{spent:,} / {config.CREDIT_BUDGET:,}</b> · est.</div>')
    if not products:
        st.info("No live products yet. Choose Add product to start monitoring.")
        return
    if "next_product" in st.session_state:
        st.session_state["selected_" + str(offline)] = st.session_state.pop("next_product")
    if len(products) > 1:
        key = "selected_" + str(offline)
        pid = st.selectbox("Product", list(products), key=key, format_func=lambda i: products[i]["title"])
    else:
        pid = next(iter(products))
    product = products[pid]
    with db.database(path) as conn:
        sellers = db.get_competitors(conn, pid)
        histories = [db.get_price_history(conn, row["id"]) for row in sellers]
        alerts = db.product_alerts(conn, pid)
    title, edit, check = st.columns([4.1, 1.9, 2.35], vertical_alignment="center")
    title.html(f'<h1 class="product">{escape(product["title"])}</h1>')
    if edit.button("Edit pricing", icon=":material/tune:", width="stretch"):
        edit_product(path, product)
    if check.button("Run check now", type="primary", icon=":material/refresh:", width="stretch",
                    disabled=not sellers, help="Simulate a drop offline" if offline else
                    "Uses Olostep credits for uncached pages. Enabled alerts can be sent."):
        run_check(path, offline, pid)
    if note := st.session_state.pop("check_note", None):
        summary, checks, usage = note
        if any("failed" in c.status for c in checks):
            st.warning(summary + " · Some prices could not be verified. See check details.")
        else:
            st.success(summary)
        with st.expander("Check details"):
            for item in checks:
                st.write(f"{item.seller} · {money(item.previous)} → {money(item.current)} · {item.status}")
            if usage:
                st.caption(usage)

    lowest = min((h[-1]["price_pkr"] for h in histories if h and h[-1]["in_stock"] == 1), default=None)
    gap = lowest - product["price_pkr"] if lowest is not None else None
    position = "No comparison" if gap is None else ("At market low" if not gap else
                 f"{money(abs(gap))} {'below' if gap > 0 else 'above'}")
    cards = [
        ("Your price", money(product["price_pkr"]), "Cost " + money(product["cost_price"]) if product["cost_price"] is not None else "Cost not set"),
        ("Lowest in stock", money(lowest), position + (" market low" if gap else "")),
        ("Competitors", str(len(sellers)), f"{sum(bool(h and h[-1]['in_stock']) for h in histories)} confirmed in stock"),
        ("Price alerts", str(len(alerts)) if len(alerts) < 10 else "10+", f"{config.DROP_THRESHOLD_PCT}% drop threshold"),
    ]
    st.html('<div class="metrics">' + "".join(f'<div><label>{k}</label><b>{v}</b><small>{s}</small></div>'
                                             for k, v, s in cards) + '</div>')
    if sellers:
        left, right = st.columns([1.85, 1], gap="medium")
        with left.container(border=True):
            a, b = st.columns([2, 1], vertical_alignment="center")
            a.html('<div class="section">Price history <small>PKR</small></div>')
            days = b.selectbox("History range", [14, 7, 30, 90], format_func=lambda n: f"{n} days",
                               label_visibility="collapsed")
            chart(product, sellers, histories, days)
            st.caption("Dashed line = your current price · Range ends at the last check")
        with right:
            recommendation(product, lowest)
        st.html('<div class="section">Competitor prices</div>')
        table(sellers, histories, offline)
    else:
        st.info("Find and approve competitors to see price history.")
    if not offline:
        search_panel(product)
        with st.expander("Connection settings", icon=":material/settings:"):
            st.caption("Local configuration only. Opening this panel does not contact any service.")
            st.write("Claude · " + ("Key present" if config.ANTHROPIC_API_KEY else "Roman Urdu fallback"))
            email_ready = all((config.SMTP_HOST, config.SMTP_USER, config.SMTP_PASSWORD,
                               config.SMTP_FROM, config.SMTP_TO))
            email_state = "Configured" if email_ready else "Missing credentials"
            st.write("Email · " + (email_state if config.SMTP_ENABLED else "Off"))
            st.write("Dashboard alerts · On")
            st.caption("After updating .env, restart Streamlit to reload settings.")
    st.html('<div class="section">Recent alerts</div>')
    if not alerts:
        st.caption("No price drops yet. Run a demo check to simulate one." if offline else "No price drops recorded yet.")
    for alert in alerts:
        when = local_time(alert["created_at"]).strftime("%d %b · %H:%M PKT")
        st.html(f"""<div class="alert"><strong>{escape(alert['seller'] or alert['site'])}
            · {money(alert['price_pkr'])}</strong> &nbsp; {when} · {escape(alert['status'])}
            <p>{escape(alert['message'])}</p></div>""")
    if offline and st.button("Reset demo", icon=":material/restart_alt:"):
        st.session_state.pop("sandbox").cleanup()
        st.session_state.pop("next_product", None)
        st.rerun()


if __name__ == "__main__":
    main()




