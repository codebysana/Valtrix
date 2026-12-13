"""Seller dashboard. Launch with python -m streamlit run dashboard.py."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo


import streamlit as st

import config
import credits
import daily
import db
import demo
import monitor

from tools import finder
from tools.matching import Product


PKT = ZoneInfo(config.MONITOR_ZONE)



def money(value: int | None) -> str:
    return "—" if value is None else f"Rs. {value:,}"


def local_time(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).astimezone(PKT)


def database_path(offline: bool) -> Path:
    if not offline:
        return config.DB_FILE
    if "sandbox" not in st.session_state:
        st.session_state.sandbox = TemporaryDirectory(prefix="monitor_demo_")
    return Path(st.session_state.sandbox.name) / "demo.db"


@st.dialog("Add product")
def add_product(path: Path, offline: bool, guided=False) -> None:
    if guided:
        st.caption('Step 1 of 3 · Enter your product and pricing. Save to review competitors.')
    if offline:
        st.caption("Demo only. Leave the URL blank to try three synthetic competitors.")
    with st.form("add_product"):
        url = st.text_input("Product URL", placeholder="https://www.daraz.pk/products/…")
        title = st.text_input("Short product title", placeholder="Include the model, size or pack count")
        price = st.number_input("Selling price (PKR)", min_value=1, value=None, step=1)
        cost = st.number_input("Cost per item (PKR, optional)", min_value=0, value=None, step=1)
        margin = st.number_input("Minimum gross margin (%)", 0.0, 99.99, 20.0)
        if not st.form_submit_button("Save product", type="primary"):
            return
    url, title = url.strip(), title.strip()
    if not title or not price or margin is None:
        st.error("Enter a title, selling price and minimum margin.")
        return
    if not offline and not finder.product_link(url):
        st.error("Use a Daraz, OLX or Zellbury HTTPS product page.")
        return
    with db.database(path) as conn:
        products = db.get_products(conn)
        if offline and not url:
            url = f"https://example.org/product/{len(products)}"
        if any(p["url"].split("?")[0] == url.split("?")[0] for p in products):
            st.error("This product already exists. Edit its pricing instead.")
            return
        pid = db.add_product(conn, url, title, price, cost, margin)
        if offline:
            demo.add_series(conn, pid, price)
    st.session_state["next_product"] = pid
    if guided:
        st.session_state.guide = "review"
    st.rerun()


@st.dialog("Edit pricing")
def edit_product(path: Path, product: sqlite3.Row) -> None:
    st.write(product["title"])
    with st.form("edit_product"):
        selling = st.number_input("Selling price (PKR)", 1, value=product["price_pkr"])
        cost = st.number_input("Cost per item (PKR, optional)", 0, value=product["cost_price"], step=1)
        margin = st.number_input("Minimum gross margin (%)", 0.0, 99.99,
                                 value=product["min_margin_pct"] if product["min_margin_pct"] is not None else 20.0)
        if st.form_submit_button("Save pricing", type="primary"):
            if margin is None or not selling:
                st.error("Enter a selling price and minimum gross margin.")
                return
            with db.database(path) as conn:
                db.update_settings(conn, product["id"], selling, cost, margin)
            st.rerun()


def search_panel(product: sqlite3.Row, guided=False) -> None:
    with db.database(config.DB_FILE) as conn:
        cap = db.rules(conn)["cap"]
    url = product["url"]
    with st.expander("Find competitors", icon=":material/search:", expanded=True):
        st.caption(f"Search Daraz, OLX and Zellbury. Estimated {config.CREDIT_COSTS['search']} credits plus up to {config.MAX_COMPETITORS} page checks. Keep up to {cap}. "
                   "Only search stores you have permission to monitor.")
        with st.form(f"search_{product['id']}"):
            a, b, c = st.columns(3)
            brand = a.text_input("Brand (optional)")
            model = b.text_input("Model (optional)")
            condition = c.selectbox("Condition", ["new", "used"])
            search = st.form_submit_button("Search with Olostep")
        if search:
            with daily.monitor_lock() as acquired:
                if not acquired:
                    st.warning("Another check is running. Try again shortly.")
                    return
                credits.start_run()
                with st.spinner("Checking candidate listings…"):
                    rows = finder.discover(Product(url, product["title"], product["price_pkr"],
                                                   brand, model, condition), refresh=True)
                st.caption(credits.run_summary())
                if rows is None:
                    st.error("Search failed. Check your API settings and credit budget.")
                    return
        pending = finder.review_file(url, "pending")
        if not pending.exists():
            return
        review = json.loads(pending.read_text(encoding="utf-8"))
        if review["product"]["price_pkr"] != product["price_pkr"] or review["product"]["url"] != url:
            st.warning("Product details changed. Search again before approving.")
            return
        selected = []
        with st.form(f"review_{product['id']}"):
            for i, row in enumerate(review["listings"], 1):
                if row["keep"]:
                    if st.checkbox(f"{i}. {row['title']} · {money(row['price_pkr'])}", key=f"pick_{row['url']}"):
                        selected.append(i)
                    st.link_button("View listing", row["url"])
                else:
                    st.caption(f"Skipped {i} · {row['title']}")
                st.caption(row["reason"])
            st.caption("Approval replaces the active list for this product. Earlier history stays saved.")
            if st.form_submit_button("Approve selected listings"):
                if not selected:
                    st.warning("Select at least one listing.")
                    return
                if len(selected) > cap:
                    st.warning(f"Keep at most {cap} listings.")
                    return
                finder.approve(url, selected)
                with db.database(config.DB_FILE) as conn:
                    db.import_approved(conn, finder.review_file(url, "approved"))
                if guided:
                    st.session_state.guide = "finish"
                st.rerun()


def run_check(path: Path, offline: bool, pid: int) -> None:
    with daily.monitor_lock() as acquired:
        if not acquired:
            st.warning("A check is already running.")
            return
        with st.spinner("Comparing prices…"):
            with db.database(path) as conn:
                if not offline:
                    credits.start_run()
                snapshots = demo.observations(conn, pid) if offline else None
                checks = monitor.run_monitor(conn, product_id=pid, demo_results=snapshots)
    drops = sum(c.status == "DROP" for c in checks)
    saved = sum(not c.status.startswith("skipped") for c in checks)
    label = "price drop" if drops == 1 else "price drops"
    summary = f"{saved} new observations · {drops} {label} · {len(checks)-saved} skipped"
    st.session_state["check_note"] = (summary, checks, "" if offline else credits.run_summary())
    st.rerun()





