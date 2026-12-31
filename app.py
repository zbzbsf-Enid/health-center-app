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
    is_ignore_expiry_item,
    parse_expiry_batches,
    get_fefo_summary_rows,
    USAGE_MONTH_LABELS,
)

st.set_page_config(page_title="衛保組衛材管理系統", page_icon="🏥", layout="wide")


def show_centered_dataframe(df, center_cols, height=None):
    """統一將指定的統計數字欄位轉為整數並置中顯示（含表頭）"""
    display_df = df.copy()
    valid_cols = [col for col in center_cols if col in display_df.columns]

    for col in valid_cols:
        display_df[col] = pd.to_numeric(display_df[col], errors="coerce").fillna(0).astype(int)

    styled_df = (
        display_df.style
        .set_properties(subset=valid_cols, **{"text-align": "center"})
        .set_table_styles([
            {"selector": "th", "props": [("text-align", "center")]}
        ])
    )

    kwargs = {"use_container_width": True, "hide_index": True}
    if height is not None:
        kwargs["height"] = height
    st.dataframe(styled_df, **kwargs)


if "items_dataset" not in st.session_state:
    st.session_state.items_dataset = load_data()

st.sidebar.title("🏥 北大衛保組")
menu = st.sidebar.radio(
    "功能選單",
    ["📊 庫存與效期總覽", "🚀 先進先出 (FEFO) 領用排序", "📝 每月盤點與進出登記", "📧 手動寄送預警測試"],
)

if st.sidebar.button("🔄 從 Google 試算表重新同步"):
    st.session_state.items_dataset = load_data()
    st.sidebar.success("已重新同步最新資料！")
    st.rerun()

# ==========================================
# 頁面 1：庫存與效期總覽（含 A4 橫式彩色報表下載）
# ==========================================
if menu == "📊 庫存與效期總覽":
    st.title("📊 衛材庫存與效期總覽（115學年度第1學期）")
    st.caption("資料來源：115年衛材統計數量(主要).xlsx / Google 試算表雙向即時同步（三角巾、紙膠帶等免效期品項自動忽略）")

    dataset = st.session_state.items_dataset
    if not dataset:
        st.warning("目前讀取不到資料，請確認 Google 試算表連線或權限設定。")
    else:
        rows = []
        expired_count = 0
        near_exp_count = 0
        low_stock_count = 0

        for item in dataset:
            qty = item.get("p7", item.get("p4", item.get("p1", 0)))
            safety = item.get("安全庫存", 0)
            exp_str = item.get("有限期限/數量", "-")
            ignore_exp = is_ignore_expiry_item(item)
            exp_status, days = get_expiry_status(exp_str, ignore_expiry=ignore_exp)
            stock_status = get_stock_status(qty, safety)

            if "已過期" in exp_status:
                expired_count += 1
            elif "即將到期" in exp_status:
                near_exp_count += 1
            if "歸零" in stock_status or "低於安全庫存" in stock_status:
                low_stock_count += 1

            row_data = {
                "品名": item.get("品名", ""),
                "現有庫存": qty,
                "單位": item.get("單位", ""),
                "安全庫存": safety,
                "庫存狀態": stock_status,
                "效期狀態": exp_status,
                "學期總使用量": item.get("總使用量", 0),
                "有效期限/數量": str(exp_str).replace("\n", " | "),
                "新增日期": item.get("新增日期", "-") or "-",
                "最後盤點日期": item.get("最後盤點日期", "-"),
            }
            for i, lbl in enumerate(USAGE_MONTH_LABELS, start=1):
                row_data[f"{lbl}使用"] = item.get(f"u{i}", 0)
            rows.append(row_data)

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

        # 統一置中所有統計數字欄位（庫存、安全庫存、學期總使用量、各月使用量）
        stat_cols = ["現有庫存", "安全庫存", "學期總使用量"] + [
            col for col in df_view.columns if "使用" in str(col)
        ]
        show_centered_dataframe(df_view, stat_cols)

        st.divider()
        st.subheader("🖨️ A4 橫式彩色報表自動生成（含 115/8～116/1 每月消耗、學期總消耗、新增日期與忽略效期標示）")
        report_date_str = get_taiwan_today().strftime("%Y-%m-%d")
        a4_html = generate_a4_html_report(dataset, report_date_str)

        st.download_button(
            label="📥 下載 A4 橫式彩色報表（開啟後可一鍵列印或另存 PDF）",
            data=a4_html.encode("utf-8"),
            file_name=f"北大衛保組_衛材盤點報表_{report_date_str}.html",
            mime="text/html",
            type="primary",
        )

# ==========================================
# 頁面 2：先進先出 (FEFO) 領用排序
# ==========================================
elif menu == "🚀 先進先出 (FEFO) 領用排序":
    st.title("🚀 先進先出 (FEFO) 批號效期領用排序")
    st.caption("自動將 Google 試算表『有限期限/數量』欄位拆解為獨立批號，並依有效日期由舊到新排列，協助現場落實先到期先出。")

    dataset = st.session_state.items_dataset
    if not dataset:
        st.warning("目前讀取不到資料，請確認 Google 試算表連線或權限設定。")
    else:
        fefo_rows = get_fefo_summary_rows(dataset)
        df_fefo = pd.DataFrame(fefo_rows)

        if df_fefo.empty:
            st.info("目前沒有可解析的批號效期資料。")
        else:
            black_cnt = (df_fefo["效期燈號"] == "⚫ 黑燈 (已過期)").sum()
            red_cnt = (df_fefo["效期燈號"] == "🔴 紅燈 (3個月內)").sum()
            yellow_cnt = (df_fefo["效期燈號"] == "🟡 黃燈 (6個月內)").sum()
            green_cnt = (df_fefo["效期燈號"] == "🟢 綠燈 (安全)").sum()

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("⚫ 黑燈（已過期）", f"{black_cnt} 筆", "立即下架隔離")
            c2.metric("🔴 紅燈（3個月內）", f"{red_cnt} 筆", "最優先領用/退換")
            c3.metric("🟡 黃燈（6個月內）", f"{yellow_cnt} 筆", "貼色貼優先領用")
            c4.metric("🟢 綠燈（安全）", f"{green_cnt} 筆", "正常儲放")

            st.divider()
            col_f1, col_f2 = st.columns([2, 2])
            with col_f1:
                light_options = [
                    "⚫ 黑燈 (已過期)",
                    "🔴 紅燈 (3個月內)",
                    "🟡 黃燈 (6個月內)",
                    "🟢 綠燈 (安全)",
                    "⚪ 效期不限 (忽略)",
                    "⚪ 無效期/備註",
                ]
                selected_lights = st.multiselect(
                    "篩選效期燈號",
                    options=light_options,
                    default=["⚫ 黑燈 (已過期)", "🔴 紅燈 (3個月內)", "🟡 黃燈 (6個月內)", "🟢 綠燈 (安全)"],
                )
            with col_f2:
                keyword = st.text_input("搜尋品名關鍵字", placeholder="例如：棉棒、膠帶、血糖試紙")

            filtered = df_fefo[df_fefo["效期燈號"].isin(selected_lights)].copy()
            if keyword.strip():
                filtered = filtered[filtered["品名"].str.contains(keyword.strip(), case=False, na=False)]

            st.markdown(f"**共篩選出 {len(filtered)} 筆批號（預設由最早到期排到最晚）：**")
            show_centered_dataframe(
                filtered[["效期燈號", "有效日期", "剩餘天數", "品名", "批號數量", "單位", "FEFO建議動作", "原始文字"]],
                ["剩餘天數", "批號數量"],
            )

            csv_bytes = filtered.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
            st.download_button(
                label="📥 下載目前 FEFO 排序清單 (CSV)",
                data=csv_bytes,
                file_name=f"衛材_FEFO領用排序_{get_taiwan_today().strftime('%Y%m%d')}.csv",
                mime="text/csv",
            )


# ==========================================
# 頁面 3：每月盤點與進出登記（Excel 大表批次編輯版）
# ==========================================
elif menu == "📝 每月盤點與進出登記":
    st.title("📝 每月盤點與進出登記")
    st.caption("像 Excel 一樣直接在表格內點選修改數量、各月使用量 (115/8~116/1)、效期、忽略效期與日期，按一次「儲存」即可全部同步回 Google 試算表！")

    today_tw = get_taiwan_today()
    today_str = today_tw.strftime("%Y-%m-%d")

    with st.expander("➕ 點此新增衛材品項（若清單中尚未建立）"):
        with st.form("add_new_item_form", clear_on_submit=True):
            nc1, nc2, nc3 = st.columns(3)
            with nc1:
                new_name = st.text_input("衛材品名 *", placeholder="例如：3M 防水貼布")
                new_unit = st.text_input("單位 *", placeholder="例如：盒、包、捲")
                new_ignore_exp = st.checkbox("忽略效期（過期沒關係，如三角巾、紙膠帶）", value=False)
            with nc2:
                new_qty = st.number_input("初始現有庫存量", min_value=0, value=0)
                new_safety = st.number_input("安全庫存警戒值", min_value=0, value=5)
                new_date = st.date_input("📅 新增/建檔日期", value=today_tw)
            with nc3:
                new_exp = st.text_area(
                    "有效期限/數量 (選填)",
                    value="-",
                    height=100,
                    help="支援格式：2028年2月10日x1包、2028年2月x1盒、YYYYMMDD/數量",
                )

            if st.form_submit_button("✅ 確認新增並同步至 Google 試算表"):
                clean_name = new_name.strip()
                clean_unit = new_unit.strip()
                if not clean_name or not clean_unit:
                    st.error("請務必填寫「衛材品名」與「單位」。")
                elif any(item.get("品名") == clean_name for item in st.session_state.items_dataset):
                    st.warning(f"「{clean_name}」已經存在於清單中，請直接在下方大表修改即可。")
                else:
                    date_str = new_date.strftime("%Y-%m-%d")
                    auto_ignore = new_ignore_exp or is_ignore_expiry_item({"品名": clean_name})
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
                        "最後盤點日期": date_str,
                        "新增日期": date_str,
                        "忽略效期": "是" if auto_ignore else "否",
                    }
                    st.session_state.items_dataset.append(new_item)
                    ok, msg = save_data(st.session_state.items_dataset)
                    if ok:
                        st.success(f"🎉 已新增 **{clean_name}**（{new_qty} {clean_unit}）— {msg}")
                    else:
                        st.warning(msg)
                    st.rerun()

    st.divider()

    dataset = st.session_state.items_dataset
    if not dataset:
        st.warning("目前讀取不到資料，請確認 Google 試算表連線或權限設定。")
    else:
        col_search, col_auto = st.columns([2, 2])
        with col_search:
            search_kw = st.text_input("🔍 快速搜尋品名（選填，留空顯示全部）", placeholder="輸入關鍵字篩選，例如：棉棒、紙膠...")
        with col_auto:
            auto_date = st.checkbox(f"儲存時，自動將有修改列的「最後盤點日期」更新為今天（{today_str}）", value=True)

        edit_rows = []
        for idx, item in enumerate(dataset):
            name = str(item.get("品名", ""))
            if search_kw and search_kw.lower() not in name.lower():
                continue
            edit_rows.append({
                "_idx": idx,
                "品名": name,
                "單位": str(item.get("單位", "")),
                "現有庫存": int(item.get("p7", item.get("p4", item.get("p1", 0))) or 0),
                "安全庫存": int(item.get("安全庫存", 0) or 0),
                "忽略效期": is_ignore_expiry_item(item),
                "有限期限/數量": str(item.get("有限期限/數量", "-")),
                "新增日期": str(item.get("新增日期", "-") or "-"),
                "最後盤點日期": str(item.get("最後盤點日期", "") or today_str),
            })

        df_edit = pd.DataFrame(edit_rows)

        with st.form("batch_edit_form"):
            edited_df = st.data_editor(
                df_edit,
                use_container_width=True,
                hide_index=True,
                height=520,
                disabled=["_idx", "品名", "單位"],
                column_config={
                    "_idx": None,
                    "品名": st.column_config.TextColumn("品名", width="medium"),
                    "單位": st.column_config.TextColumn("單位", width="small"),
                    "現有庫存": st.column_config.NumberColumn("現有庫存", min_value=0, step=1, format="%d"),
                    "安全庫存": st.column_config.NumberColumn("安全庫存", min_value=0, step=1, format="%d"),
                    "忽略效期": st.column_config.CheckboxColumn("忽略效期", help="勾選後過期不會跳出紅字警報"),
                    "有限期限/數量": st.column_config.TextColumn("有限期限/數量 (多批號用 | 或換行分隔)", width="large"),
                    "新增日期": st.column_config.TextColumn("新增日期 (YYYY-MM-DD)", width="small"),
                    "最後盤點日期": st.column_config.TextColumn("最後盤點日期 (YYYY-MM-DD)", width="small"),
                },
            )

            submitted = st.form_submit_button("💾 一次儲存所有變更並雙向同步回 Google 試算表", type="primary")
            if submitted:
                changed_count = 0
                for i in range(len(edited_df)):
                    orig_idx = int(edited_df.iloc[i]["_idx"])
                    new_qty = int(edited_df.iloc[i]["現有庫存"])
                    new_safety = int(edited_df.iloc[i]["安全庫存"])
                    new_ignore = bool(edited_df.iloc[i]["忽略效期"])
                    new_exp = str(edited_df.iloc[i]["有限期限/數量"]).strip() or "-"
                    new_add_date = str(edited_df.iloc[i]["新增日期"]).strip() or "-"
                    new_date = str(edited_df.iloc[i]["最後盤點日期"]).strip() or today_str

                    old_qty = int(dataset[orig_idx].get("p7", dataset[orig_idx].get("p4", dataset[orig_idx].get("p1", 0))) or 0)
                    old_safety = int(dataset[orig_idx].get("安全庫存", 0) or 0)
                    old_ignore = is_ignore_expiry_item(dataset[orig_idx])
                    old_exp = str(dataset[orig_idx].get("有限期限/數量", "-")).strip() or "-"
                    old_add_date = str(dataset[orig_idx].get("新增日期", "-") or "-").strip()
                    old_date = str(dataset[orig_idx].get("最後盤點日期", "")).strip()

                    is_changed = (
                        new_qty != old_qty
                        or new_safety != old_safety
                        or new_ignore != old_ignore
                        or new_exp != old_exp
                        or new_add_date != old_add_date
                        or new_date != old_date
                    )

                    if is_changed:
                        dataset[orig_idx]["p7"] = new_qty
                        dataset[orig_idx]["安全庫存"] = new_safety
                        dataset[orig_idx]["忽略效期"] = "是" if new_ignore else "否"
                        dataset[orig_idx]["有限期限/數量"] = new_exp
                        dataset[orig_idx]["新增日期"] = new_add_date
                        dataset[orig_idx]["最後盤點日期"] = today_str if (auto_date and new_date == old_date) else new_date
                        changed_count += 1

                if changed_count == 0:
                    st.info("沒有偵測到任何修改。")
                else:
                    st.session_state.items_dataset = dataset
                    ok, msg = save_data(dataset)
                    if ok:
                        st.success(f"✅ 已批次更新 **{changed_count}** 項衛材 — {msg}")
                    else:
                        st.warning(msg)
                    st.rerun()

# ==========================================
# 頁面 4：手動寄送預警測試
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
                qty = item.get("p7", item.get("p4", item.get("p1", 0)))
                safety = item.get("安全庫存", 0)
                ignore_exp = is_ignore_expiry_item(item)
                exp_status, _ = get_expiry_status(item.get("有限期限/數量", "-"), ignore_expiry=ignore_exp)
                stock_status = get_stock_status(qty, safety)
                if ("正常" not in exp_status and "效期不限" not in exp_status) or "充足" not in stock_status:
                    alerts.append(f"- {name} | 庫存: {qty} ({stock_status}) | 效期: {exp_status}")

            body = f"【衛保組衛材預警測試】\n盤點掃描日期：{get_taiwan_today()}\n\n"
            body += "\n".join(alerts) if alerts else "🎉 所有衛材效期與庫存皆正常！"

            try:
                send_smtp_email(sender, app_pwd, recipient, f"【衛保組手動測試】衛材效期與庫存通知 ({get_taiwan_today()})", body)
                st.success("✅ 測試信發送成功！請至收件信箱查收。")
            except Exception as e:
                st.error(f"❌ 發送失敗：{e}")
