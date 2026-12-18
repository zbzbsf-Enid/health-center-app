import streamlit as st
import pandas as pd
from core import (
    load_data,
    save_data,
    get_expiry_status,
    get_stock_status,
    get_taiwan_today,
    send_smtp_email,
)

st.set_page_config(page_title="衛保組衛材管理系統", page_icon="🏥", layout="wide")

# 初始化資料（從 Google 試算表讀取）
if "items_dataset" not in st.session_state:
    st.session_state.items_dataset = load_data()

# 側邊欄導覽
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
# 頁面 1：庫存與效期總覽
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

        # 儀表板指標卡片
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("總衛材品項數", len(rows))
        c2.metric("🔴 已過期品項", expired_count)
        c3.metric("🟠 180天內到期", near_exp_count)
        c4.metric("⚠️ 低庫存/歸零", low_stock_count)

        df_view = pd.DataFrame(rows)
        filter_opt = st.selectbox(
            "篩選檢視",
            ["顯示全部", "只看異常 (過期/即期/低庫存)", "只看已過期", "只看低於安全庫存"],
        )

        if filter_opt == "只看異常 (過期/即期/低庫存)":
            df_view = df_view[
                df_view["效期狀態"].str.contains("已過期|即將到期")
                | df_view["庫存狀態"].str.contains("歸零|低於安全庫存")
            ]
        elif filter_opt == "只看已過期":
            df_view = df_view[df_view["效期狀態"].str.contains("已過期")]
        elif filter_opt == "只看低於安全庫存":
            df_view = df_view[df_view["庫存狀態"].str.contains("歸零|低於安全庫存")]

        st.dataframe(df_view, use_container_width=True, hide_index=True)

# ==========================================
# 頁面 2：每月盤點與進出登記（含新增品項 + 自動帶入日期）
# ==========================================
elif menu == "📝 每月盤點與進出登記":
    st.title("📝 每月盤點與進出登記")
    st.caption("修改後會即時雙向寫回 Google 試算表，並自動記錄盤點日期（台灣時間）。")

    today_tw = get_taiwan_today()

    # ➕ 新增衛材品項折疊表單
    with st.expander("➕ 點此新增衛材品項（若清單中尚未建立）"):
        with st.form("add_new_item_form", clear_on_submit=True):
            nc1, nc2, nc3 = st.columns(3)
            with nc1:
                new_name = st.text_input("衛材品名 *", placeholder="例如：3M 防水貼布")
                new_unit = st.text_input("單位 *", placeholder="例如：盒、包、捲")
            with nc2:
                new_qty = st.number_input("初始現有庫存量", min_value=0, value=0)
                new_safety = st.number_input("安全庫存警戒值", min_value=0, value=5)
                new_date = st.date_input("📅 建檔/盤點日期", value=today_tw)
            with nc3:
                new_exp = st.text_area(
                    "有效期限/數量 (選填)",
                    value="-",
                    height=100,
                    help="格式：YYYYMMDD/數量，多批號請換行；無效期請填 -",
                )

            if st.form_submit_button("✅ 確認新增並同步至 Google 試算表"):
                clean_name = new_name.strip()
                clean_unit = new_unit.strip()
                if not clean_name or not clean_unit:
                    st.error("請務必填寫「衛材品名」與「單位」。")
                elif any(item.get("品名") == clean_name for item in st.session_state.items_dataset):
                    st.warning(f"「{clean_name}」已經存在於清單中，請直接從下方下拉選單盤點即可。")
                else:
                    new_item = {
                        "品名": clean_name,
                        "單位": clean_unit,
                        "安全庫存": int(new_safety),
                        "p1": int(new_qty), "p2": int(new_qty), "u1": 0,
                        "p3": int(new_qty), "u2": 0, "p4": int(new_qty), "u3": 0,
                        "p5": int(new_qty), "u4": 0, "p6": int(new_qty), "u5": 0,
                        "p7": int(new_qty), "u6": 0,
                        "總使用量": 0,
                        "有限期限/數量": new_exp.strip() if new_exp.strip() else "-",
                        "最後盤點日期": new_date.strftime("%Y-%m-%d"),
                    }
                    st.session_state.items_dataset.append(new_item)
                    ok, msg = save_data(st.session_state.items_dataset)
                    if ok:
                        st.success(f"🎉 已新增 **{clean_name}**（{new_qty} {clean_unit}）— {msg}")
                    else:
                        st.warning(msg)
                    st.rerun()

    st.divider()

    # 📝 既有品項盤點表單
    dataset = st.session_state.items_dataset
    if dataset:
        item_names = [item.get("品名", "") for item in dataset]
        selected_name = st.selectbox("選擇要盤點或修改的衛材", item_names)
        idx = item_names.index(selected_name)
        current_item = dataset[idx]

        with st.form("update_item_form"):
            col1, col2 = st.columns(2)
            with col1:
                check_date = st.date_input("📅 盤點日期（自動帶入台灣今日）", value=today_tw)
                new_current_qty = st.number_input(
                    f"現有庫存數量（單位：{current_item.get('單位', '')}）",
                    min_value=0,
                    value=int(current_item.get("p7", current_item.get("p1", 0)) or 0),
                )
                new_safety_stock = st.number_input(
                    "安全庫存警戒值",
                    min_value=0,
                    value=int(current_item.get("安全庫存", 0) or 0),
                )
            with col2:
                new_exp_str = st.text_area(
                    "有效期限/數量（多批號請換行，格式 YYYYMMDD/數量）",
                    value=str(current_item.get("有限期限/數量", "-")),
                    height=150,
                )

            if st.form_submit_button("💾 儲存盤點結果並同步回試算表"):
                dataset[idx]["p7"] = int(new_current_qty)
                dataset[idx]["安全庫存"] = int(new_safety_stock)
                dataset[idx]["有限期限/數量"] = new_exp_str.strip() if new_exp_str.strip() else "-"
                dataset[idx]["最後盤點日期"] = check_date.strftime("%Y-%m-%d")

                st.session_state.items_dataset = dataset
                ok, msg = save_data(dataset)
                if ok:
                    st.success(f"✅ 已更新 **{selected_name}**（盤點日：{check_date.strftime('%Y-%m-%d')}）— {msg}")
                else:
                    st.warning(msg)
                st.rerun()

# ==========================================
# 頁面 3：手動寄送預警測試
# ==========================================
elif menu == "📧 手動寄送預警測試":
    st.title("📧 手動寄送預警信測試")

    default_sender = st.secrets.get("SENDER_EMAIL", "zbzbsf@gm.ntpu.edu.tw") if hasattr(st, "secrets") else "zbzbsf@gm.ntpu.edu.tw"
    default_recipient = st.secrets.get("RECIPIENT_EMAIL", "health@mail.ntpu.edu.tw") if hasattr(st, "secrets") else "health@mail.ntpu.edu.tw"

    with st.form("manual_email_form"):
        sender = st.text_input("寄件者 Gmail", value=default_sender)
        app_pwd = st.text_input("16 位數 Google 應用程式密碼", type="password", help="建議設定於 Streamlit Secrets")
        recipient = st.text_input("收件者 Email（多人請用逗號分隔）", value=default_recipient)
        if st.form_submit_button("📨 立即掃描並寄出測試信"):
            dataset = st.session_state.items_dataset
            alerts = []
            for item in dataset:
                name = item.get("品名", "")
                qty = item.get("p7", item.get("p1", 0))
                safety = item.get("安全庫存", 0)
                exp_status, _ = get_expiry_status(item.get("有限期限/數量", "-"))
                stock_status = get_stock_status(qty, safety)
                if "正常" not in exp_status or "充足" not in stock_status:
                    alerts.append(f"- {name} | 庫存: {qty} ({stock_status}) | 效期: {exp_status}")

            body = f"【衛保組衛材預警測試】\n盤點掃描日期：{get_taiwan_today()}\n\n"
            body += "\n".join(alerts) if alerts else "🎉 所有衛材效期與庫存皆正常！"

            try:
                send_smtp_email(sender, app_pwd, recipient, f"【衛保組手動測試】衛材效期與庫存通知 ({get_taiwan_today()})", body)
                st.success("✅ 測試信發送成功！請至收件信箱查收。")
            except Exception as e:
                st.error(f"❌ 發送失敗：{e}")
