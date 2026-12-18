 import streamlit as st
import pandas as pd
import datetime
from core import load_data, save_data, get_expiry_status, get_stock_status, send_smtp_email

# ==========================================
# 1. 頁面基本設定
# ==========================================
st.set_page_config(
    page_title="北大衛保組 - 衛材盤點與效期預警系統",
    page_icon="🩹",
    layout="wide"
)

custom_css = """
<style>
    :root {
        --primary-green: #1b5e20;
        --header-bg: #e8f5e9;
        --header-text: #1b5e20;
        --alt-row-bg: #fdfdfd;
        --border-color: #c8e6c9;
    }
    .a4-container {
        background-color: #ffffff;
        width: 100%;
        max-width: 1150px;
        margin: 0 auto;
        padding: 25px 30px;
        box-shadow: 0 4px 15px rgba(0,0,0,0.06);
        border-radius: 8px;
        border: 1px solid #e0e0e0;
        font-family: "PingFang TC", "Microsoft JhengHei", sans-serif;
    }
    .report-header { text-align: center; margin-bottom: 20px; border-bottom: 2px solid var(--primary-green); padding-bottom: 10px; }
    .report-title { font-size: 22px; font-weight: 700; color: var(--primary-green); letter-spacing: 1px; }
    .report-meta { font-size: 13px; color: #555555; margin-top: 6px; display: flex; justify-content: space-between; }
    .report-table { width: 100%; border-collapse: collapse; font-size: 11px; color: #333333; margin-top: 10px; }
    .report-table th { background-color: var(--header-bg); color: var(--header-text); font-weight: 600; padding: 6px 3px; border: 1px solid var(--border-color); text-align: center; vertical-align: middle; white-space: pre-line; }
    .report-table td { padding: 5px 3px; border: 1px solid #e0e0e0; text-align: center; vertical-align: middle; }
    .report-table tr:nth-child(even) { background-color: var(--alt-row-bg); }
    .text-left { text-align: left !important; padding-left: 6px !important; }
    .font-bold { font-weight: bold; }
    .bg-stock { background-color: #e8f5e9 !important; color: #1b5e20; font-weight: bold; }
    .sign-section { margin-top: 30px; display: flex; justify-content: space-between; font-size: 13px; color: #444; padding: 0 10px; }
    @media print {
        @page { size: A4 landscape; margin: 6mm; }
        section[data-testid="stSidebar"], .stButton, header, footer { display: none !important; }
        .a4-container { box-shadow: none !important; border: none !important; padding: 0 !important; width: 100% !important; max-width: none !important; }
    }
</style>
"""

# 載入持久化資料
if 'items_dataset' not in st.session_state:
    st.session_state.items_dataset = load_data()

df_all = pd.DataFrame(st.session_state.items_dataset)

# 計算全批號最急迫效期與低庫存狀態
expiry_results = df_all['有限期限/數量'].apply(get_expiry_status)
df_all['效期狀態'] = [res[0] for res in expiry_results]
df_all['剩餘天數'] = [res[1] for res in expiry_results]
df_all['庫存狀態'] = df_all.apply(lambda r: get_stock_status(r['p7'], r.get('安全庫存', 5)), axis=1)

# ==========================================
# 2. 側邊欄導覽
# ==========================================
st.sidebar.title("🩹 衛材盤點與預警系統")
st.sidebar.caption("國立臺北大學衛生保健組")
menu = st.sidebar.radio(
    "功能選單",
    (
        "📝 每月盤點與進出登記", 
        "⏰ 效期與低庫存預警 (Email)",
        "📋 學期衛材統計大表 (A4)"
    ),
    index=0
)

# 月份與大表欄位精準對應表（解決先前月份選單無作用的問題）
MONTH_FIELD_MAP = {
    "2月 (第2學期期初)": ("p1", "p2", "u1"),
    "3月": ("p2", "p3", "u2"),
    "4月": ("p3", "p4", "u3"),
    "5月": ("p4", "p5", "u4"),
    "6月": ("p5", "p6", "u5"),
    "7月 (第2學期期末)": ("p6", "p7", "u6"),
    "8月 (第1學期期初)": ("p1", "p2", "u1"),
    "9月": ("p2", "p3", "u2"),
    "10月": ("p3", "p4", "u3"),
    "11月": ("p4", "p5", "u4"),
    "12月": ("p5", "p6", "u5"),
    "1月 (第1學期期末)": ("p6", "p7", "u6"),
}

# ==========================================
# 3. 功能 1：📝 每月盤點與進出登記
# ==========================================
if menu == "📝 每月盤點與進出登記":
    st.title("📝 每月衛材實體盤點與異動登記")
    st.caption("選擇盤點月份並填寫異動數量，系統將自動寫入本地資料庫並同步更新學期統計大表。")

    with st.form("simple_check_form"):
        col1, col2 = st.columns(2)
        
        with col1:
            check_month = st.selectbox("盤點月份", list(MONTH_FIELD_MAP.keys()), index=5)
            prev_p_col, curr_p_col, curr_u_col = MONTH_FIELD_MAP[check_month]
            
            item_selected = st.selectbox("選擇衛材品項", df_all['品名'].tolist())
            current_item = df_all[df_all['品名'] == item_selected].iloc[0]
            
            start_qty = int(current_item[prev_p_col])
            unit = current_item['單位']
            
            st.info(f"📌 **{item_selected}** ({check_month}) 期初帳面庫存：**{start_qty} {unit}**")
            st.caption(f"目前效期：{current_item['效期狀態']} ｜ 庫存：{current_item['庫存狀態']}")

        with col2:
            buy_qty = st.number_input("➕ 本月進貨/採購量", min_value=0, value=0)
            waste_qty = st.number_input("✖️ 本月過期報銷/損耗量", min_value=0, value=0)
            real_qty = st.number_input(f"🔍 本月現場實際剩餘量 ({unit})", min_value=0, value=int(current_item[curr_p_col]))

            calculated_usage = start_qty + buy_qty - waste_qty - real_qty
            
            if calculated_usage >= 0:
                st.success(f"🧮 系統計算本月實際消耗量：**{calculated_usage} {unit}**（含報銷總耗用：{calculated_usage + waste_qty} {unit}）")
            else:
                st.warning("⚠️ 現場實查剩餘量高於期初+進貨，將自動校正庫存。")

            expiry_input = st.text_area("📅 有效期限與批號註記 (多批號請換行，格式：YYYYMMDD/數量)", value=str(current_item['有限期限/數量']), height=80)
            safety_input = st.number_input("🛡️ 安全庫存警戒值", min_value=0, value=int(current_item.get('安全庫存', 5)))

        submit_btn = st.form_submit_button("💾 儲存並寫入資料庫")

        if submit_btn:
            for item in st.session_state.items_dataset:
                if item['品名'] == item_selected:
                    item[curr_p_col] = real_qty
                    # 同步更新最新現有庫存 p7
                    if curr_p_col != 'p7':
                        item['p7'] = real_qty
                    item[curr_u_col] = max(0, calculated_usage) + waste_qty
                    item['總使用量'] = sum(item[f'u{i}'] for i in range(1, 7))
                    item['有限期限/數量'] = expiry_input.strip()
                    item['安全庫存'] = safety_input
                    break
            
            save_data(st.session_state.items_dataset)
            st.success(f"🎉 已永久儲存！**{item_selected}** 已更新至本地資料庫。")
            st.rerun()

    st.markdown("---")
    st.subheader("📋 現有衛材庫存與雙重預警總覽")
    st.dataframe(
        df_all[['品名', '單位', 'p7', '安全庫存', '庫存狀態', '效期狀態', '有限期限/數量']],
        column_config={
            "品名": "衛材品名",
            "單位": "單位",
            "p7": "目前最新庫存",
            "安全庫存": "安全水位",
            "庫存狀態": "庫存預警",
            "效期狀態": "效期預警 (全批號掃描)",
            "有限期限/數量": "有效期限與批號"
        },
        use_container_width=True,
        hide_index=True
    )

# ==========================================
# 4. 功能 2：⏰ 效期與低庫存雙重預警與寄信
# ==========================================
elif menu == "⏰ 效期與低庫存預警 (Email)":
    st.title("⏰ 衛材效期與低庫存雙重自動預警")
    st.caption("系統全面掃描所有批號效期與安全庫存水位，並支援透過保密環境變數發送通知。")

    expired_df = df_all[df_all['效期狀態'].str.contains('已過期')]
    warning_df = df_all[df_all['效期狀態'].str.contains('即將到期')]
    low_stock_df = df_all[~df_all['庫存狀態'].str.contains('充足')]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("📦 衛材總品項", f"{len(df_all)} 項")
    c2.metric("🔴 已過期 (急報銷)", f"{len(expired_df)} 項")
    c3.metric("🟠 近半年到期", f"{len(warning_df)} 項")
    c4.metric("⚠️ 低庫存/歸零", f"{len(low_stock_df)} 項")

    st.markdown("---")
    
    # 合併所有異常項目（去重複）
    alert_df = df_all[(df_all['效期狀態'] != "🟢 效期正常") | (df_all['庫存狀態'] != "🟢 庫存充足")].copy()
    
    if len(alert_df) > 0:
        st.subheader("🚨 需關注/處理之衛材清單")
        st.dataframe(
            alert_df[['品名', '單位', 'p7', '庫存狀態', '效期狀態', '有限期限/數量']],
            use_container_width=True,
            hide_index=True
        )

        st.markdown("### ✉️ 發送預警通知信")
        
        # 優先從 st.secrets 讀取保密設定，避免帳密暴露於畫面
        default_sender = st.secrets.get("SENDER_EMAIL", "") if hasattr(st, "secrets") else ""
        default_pwd = st.secrets.get("GMAIL_APP_PASSWORD", "") if hasattr(st, "secrets") else ""
        default_recipient = st.secrets.get("RECIPIENT_EMAIL", "health@mail.ntpu.edu.tw") if hasattr(st, "secrets") else "health@mail.ntpu.edu.tw"

        col_m1, col_m2 = st.columns(2)
        with col_m1:
            sender_email = st.text_input("系統發件者 Gmail：", value=default_sender, placeholder="請輸入發信 Gmail 或於 Secrets 設定")
            sender_password = st.text_input("Google 16 位數應用程式密碼：", value=default_pwd, type="password", help="建議設定於 Streamlit Secrets 中以確保安全")
        with col_m2:
            recipient_email = st.text_input("接收通知之 Email (多筆可用 ; 或 , 分隔)：", value=default_recipient)
            email_subject = f"【衛保組預警通知】衛材效期與低庫存異常清單 ({datetime.date.today().strftime('%Y-%m-%d')})"

        items_detail = ""
        for _, r in alert_df.iterrows():
            clean_exp = str(r['有限期限/數量']).replace('\n', ' / ')
            items_detail += f"• {r['品名']} (現存: {r['p7']} {r['單位']})｜{r['庫存狀態']}｜{r['效期狀態']} [批號: {clean_exp}]\n"
            
        email_body = f"""衛保組同仁/主管 您好：

以下為今日系統自動掃描之【衛材效期與低庫存預警清單】，請協助留意並進行報銷或請購流程：

{items_detail}
發起時間：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}
國立臺北大學衛生保健組 衛材管理系統
"""

        st.text_area("預覽即將發送之信件內文：", value=email_body, height=200)

        if st.button("🚀 立即發送預警通知 Email"):
            try:
                with st.spinner("透過 TLS 加密通道寄送中，請稍候..."):
                    send_smtp_email(sender_email, sender_password, recipient_email, email_subject, email_body)
                st.success(f"🎉 郵件已成功寄出！收件人 ({recipient_email}) 將立即收到通知。")
            except Exception as e:
                st.error(f"❌ 寄送失敗：{str(e)}")
    else:
        st.success("🎉 目前所有衛材效期與庫存皆正常！")

# ==========================================
# 5. 功能 3：📋 學期衛材統計大表 (A4 自動產出)
# ==========================================
elif menu == "📋 學期衛材統計大表 (A4)":
    st.title("📋 學期衛材使用統計庫存大表")

    col_sel1, col_sel2 = st.columns([1, 1])
    with col_sel1:
        academic_year = st.selectbox("選擇學年度", ["114", "115", "116"], index=0)
    with col_sel2:
        semester = st.selectbox("選擇學期", ["第2學期 (2月~7月)", "第1學期 (8月~次年1月)"], index=0)

    ay_int = int(academic_year)
    if "第2學期" in semester:
        start_year = ay_int + 1
        end_year = ay_int + 1
        subtitle_date = f"{start_year}年2月 ～ {end_year}年7月"
        m_headers = [
            f"{start_year}/2<br>盤點", f"{start_year}/3<br>盤點", f"{start_year}/2<br>使用",
            f"{start_year}/4<br>盤點", f"{start_year}/3<br>使用", f"{start_year}/5<br>盤點",
            f"{start_year}/4<br>使用", f"{start_year}/6<br>盤點", f"{start_year}/5<br>使用",
            f"{start_year}/7<br>盤點", f"{start_year}/6<br>使用", f"{start_year}/8<br>盤點",
            f"{start_year}/7<br>使用"
        ]
    else:
        start_year = ay_int
        end_year = ay_int + 1
        subtitle_date = f"{start_year}年8月 ～ {end_year}年1月"
        m_headers = [
            f"{start_year}/8<br>盤點", f"{start_year}/9<br>盤點", f"{start_year}/8<br>使用",
            f"{start_year}/10<br>盤點", f"{start_year}/9<br>使用", f"{start_year}/11<br>盤點",
            f"{start_year}/10<br>使用", f"{start_year}/12<br>盤點", f"{start_year}/11<br>使用",
            f"{end_year}/1<br>盤點", f"{start_year}/12<br>使用", f"{end_year}/2<br>盤點",
            f"{end_year}/1<br>使用"
        ]

    sem_table_rows = ""
    for _, row in df_all.iterrows():
        expiry_fmt = str(row['有限期限/數量']).replace('\n', '<br>')
        sem_table_rows += (
            f"<tr>"
            f"<td class='text-left font-bold'>{row['品名']}</td>"
            f"<td>{row['單位']}</td>"
            f"<td>{row['p1']}</td><td>{row['p2']}</td><td>{row['u1']}</td>"
            f"<td>{row['p3']}</td><td>{row['u2']}</td><td>{row['p4']}</td>"
            f"<td>{row['u3']}</td><td>{row['p5']}</td><td>{row['u4']}</td>"
            f"<td>{row['p6']}</td><td>{row['u5']}</td><td>{row['p7']}</td>"
            f"<td>{row['u6']}</td>"
            f"<td class='bg-stock'>{row['總使用量']}</td>"
            f"<td class='text-left' style='font-size: 10px; line-height: 1.2;'>{expiry_fmt}</td>"
            f"</tr>"
        )

    sem_html = f"""
    {custom_css}
    <div class="a4-container">
        <div class="report-header">
            <div class="report-title">{academic_year}學年度{semester[:4]}學期衛材使用統計表</div>
            <div class="report-meta">
                <span><b>統計區間：</b>{subtitle_date}</span>
                <span><b>國立臺北大學衛生保健組</b></span>
            </div>
        </div>
        <table class="report-table">
            <thead>
                <tr>
                    <th style="width: 16%;">品名</th>
                    <th style="width: 4%;">單位</th>
                    <th>{m_headers[0]}</th><th>{m_headers[1]}</th><th>{m_headers[2]}</th>
                    <th>{m_headers[3]}</th><th>{m_headers[4]}</th><th>{m_headers[5]}</th>
                    <th>{m_headers[6]}</th><th>{m_headers[7]}</th><th>{m_headers[8]}</th>
                    <th>{m_headers[9]}</th><th>{m_headers[10]}</th><th>{m_headers[11]}</th>
                    <th>{m_headers[12]}</th>
                    <th style="background-color: #c8e6c9;">總使用量</th>
                    <th style="width: 14%;">有效期限/數量</th>
                </tr>
            </thead>
            <tbody>{sem_table_rows}</tbody>
        </table>
        <div class="sign-section">
            <div>承辦人：__________________</div>
            <div>衛保組組長：__________________</div>
        </div>
    </div>
    """
    st.html(sem_html)

    st.markdown("<br>", unsafe_allow_html=True)
    csv_bytes = df_all.to_csv(index=False).encode('utf-8-sig')
    st.download_button("📥 下載完整學期統計大表 (CSV/Excel)", data=csv_bytes, file_name=f"{academic_year}學年度_全品項衛材統計大表.csv", mime="text/csv", use_container_width=True)
