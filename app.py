import streamlit as st
import pandas as pd
from core import (
    load_data,
    save_data,
    get_expiry_status,
    get_stock_status,
    get_taiwan_today,
    send_smtp_email,
    generate_a4_html_report,
)

st.set_page_config(page_title="衛保組衛材管理系統", page_icon="🏥", layout="wide")

if "items_dataset" not in st.session_state:
    st.session_state.items_dataset = load_data()

st.sidebar.title("🏥 北大衛保組")
menu = st.sidebar.radio(
    "功能選單",
    ["📊 庫存與效期總覽", "📝 每月盤點與進出登記", "📧 手動寄送預警測試"],
)

if st.sidebar.button("🔄 從 Google 試算表重新同步"):
    st.session_state.items_dataset = load_data()
    st.sidebar.success("已重新同步最新資料！")
    st.rerun()

# ==========================================
# 頁面 1：庫存與效期總覽（含 A4 彩色報表下載）
# ==========================================
if menu == "📊 庫存與效期總覽":
    st.title("📊 衛材庫存與效期總覽")
    st.caption("資料來源：Google 試算表雙向即時同步")

    dataset = st.session_state.items_dataset
    if not dataset:
        st.warning("目前讀取不到資料，請確認 Google 試算表連線或權限設定。")
    else:
        rows = []
        expired_count = 0
        near_exp_count = 0
        low_stock_count = 0

        for item in dataset:
            qty = item.get("p7", item.get("p1", 0))
            safety = item.get("安全庫存", 0)
            exp_str = item.get("有限期限/數量", "-")
            exp_status, days = get_expiry_status(exp_str)
            stock_status = get_stock_status(qty, safety)

            if "已過期" in exp_status:
                expired_count += 1
            elif "即將到期" in exp_status:
                near_exp_count += 1
            if "歸零" in stock_status or "低於安全庫存" in stock_status:
                low_stock_count += 1

rows.append({
                "品名": item.get("品名", ""),
                "現有庫存": qty,
                "單位": item.get("單位", ""),
                "安全庫存": safety,
                "庫存狀態": stock_status,
                "效期狀態": exp_status,
                "有效期限/數量": str(exp_str).replace("\n", " | "),
                "最後盤點日期": item.get("最後盤點日期", "-"),
            })
