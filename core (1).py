import os
import re
import json
import smtplib
import datetime
import pandas as pd
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import gspread
from google.oauth2.service_account import Credentials

DATA_FILE = "inventory_data.json"
SHEET_ID = "12gjsQ8Zh3Ozf4_k9tFn_r2XMj4EEOFXwo2NppOhrZ90"
SHEET_NAME = "items"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

COLUMNS = [
    "品名", "單位", "安全庫存",
    "p1", "p2", "u1", "p3", "u2", "p4", "u3", "p5", "u4", "p6", "u5", "p7", "u6",
    "總使用量", "有限期限/數量", "最後盤點日期", "新增日期", "忽略效期"
]

# 預設忽略效期（過期沒關係）的品項關鍵字
DEFAULT_IGNORE_EXPIRY_KEYWORDS = ["三角巾", "紙膠帶", "透氣紙膠", "紙膠"]


def get_taiwan_today():
    """取得台灣時區 (UTC+8) 的今天日期"""
    tw_tz = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(tw_tz).date()


def _get_gsheet_client():
    """從環境變數 (GitHub Actions) 或 Streamlit Secrets 讀取 GCP 金鑰並建立連線"""
    creds_dict = None

    env_json = os.environ.get("GCP_SERVICE_ACCOUNT_JSON")
    if env_json:
        try:
            creds_dict = json.loads(env_json)
        except Exception:
            pass

    if creds_dict is None:
        try:
            import streamlit as st
            if "gcp_service_account" in st.secrets:
                creds_dict = dict(st.secrets["gcp_service_account"])
        except Exception:
            pass

    if not creds_dict:
        return None

    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    return gspread.authorize(creds)


def is_ignore_expiry_item(item):
    """判斷該衛材是否設定為忽略效期（過期沒關係）"""
    flag = str(item.get("忽略效期", "")).strip().lower()
    if flag in ("y", "yes", "true", "1", "是"):
        return True
    if flag in ("n", "no", "false", "0", "否"):
        return False
    name = str(item.get("品名", ""))
    return any(kw in name for kw in DEFAULT_IGNORE_EXPIRY_KEYWORDS)


def load_data():
    """優先從 Google 試算表讀取最新資料，失敗則退回本地 JSON 備份"""
    try:
        gc = _get_gsheet_client()
        if gc:
            sh = gc.open_by_key(SHEET_ID)
            ws = sh.worksheet(SHEET_NAME)
            records = ws.get_all_records()
            if records:
                save_local_backup(records)
                return records
    except Exception as e:
        print(f"⚠️ 讀取 Google 試算表失敗，改用本地備份：{e}")

    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    return []


def save_local_backup(dataset):
    """寫入本地 JSON 備份"""
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(dataset, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def save_data(dataset):
    """雙向儲存：同時更新本地備份與寫回 Google 試算表"""
    save_local_backup(dataset)

    try:
        gc = _get_gsheet_client()
        if not gc:
            return False, "未偵測到 GCP_SERVICE_ACCOUNT 金鑰，僅儲存於本地備份。"

        sh = gc.open_by_key(SHEET_ID)
        ws = sh.worksheet(SHEET_NAME)

        df = pd.DataFrame(dataset)
        for col in COLUMNS:
            if col not in df.columns:
                if col in ("有限期限/數量", "最後盤點日期", "新增日期"):
                    df[col] = "-"
                elif col == "忽略效期":
                    df[col] = "否"
                else:
                    df[col] = 0
        df = df[COLUMNS].fillna("")

        values = [df.columns.tolist()] + df.values.tolist()
        ws.clear()
        ws.update(range_name="A1", values=values)
        return True, "已成功雙向同步至 Google 試算表！"
    except Exception as e:
        return False, f"寫回 Google 試算表失敗（已存於本地）：{e}"


def get_expiry_status(exp_str, ignore_expiry=False):
    """掃描所有批號行數，找出距離今天最近（最急迫）的效期；若設定忽略效期則不列入警報"""
    if ignore_expiry:
        return "⚪ 效期不限 (忽略)", 99999

    if not exp_str or str(exp_str).strip() == "-":
        return "🟢 效期正常", 99999

    lines = str(exp_str).strip().split("\n")
    min_diff_days = 99999
    today = pd.to_datetime(get_taiwan_today())

    for line in lines:
        date_part = line.split("/")[0].strip()
        if len(date_part) == 8:
            formatted = f"{date_part[:4]}-{date_part[4:6]}-{date_part[6:]}"
        elif len(date_part) == 6:
            formatted = f"{date_part[:4]}-{date_part[4:6]}-28"
        else:
            continue

        try:
            exp_dt = pd.to_datetime(formatted)
            diff_days = (exp_dt - today).days
            if diff_days < min_diff_days:
                min_diff_days = diff_days
        except Exception:
            continue

    if min_diff_days == 99999:
        return "🟢 效期正常", 99999
    elif min_diff_days < 0:
        return f"🔴 已過期 ({abs(min_diff_days)}天前)", min_diff_days
    elif min_diff_days <= 180:
        return f"🟠 即將到期 ({min_diff_days}天後)", min_diff_days
    else:
        return "🟢 效期正常", min_diff_days


def get_stock_status(current_qty, safety_stock):
    """判斷低庫存預警"""
    try:
        current_qty = int(current_qty)
        safety_stock = int(safety_stock)
    except Exception:
        return "🟢 庫存充足"

    if current_qty == 0:
        return "🚨 庫存歸零 (急需請購)"
    elif current_qty <= safety_stock:
        return f"⚠️ 低於安全庫存 (安全值:{safety_stock})"
    return "🟢 庫存充足"


def _to_int(val):
    try:
        if val is None or str(val).strip() == "":
            return 0
        return int(float(val))
    except Exception:
        return 0


def get_usage_summary(item):
    """取得單一品項的各月消耗量 (u1~u6) 與學期總消耗量"""
    u_list = [_to_int(item.get(f"u{i}", 0)) for i in range(1, 7)]
    total_usage = _to_int(item.get("總使用量", 0))
    calc_total = sum(u_list)
    if total_usage == 0 and calc_total > 0:
        total_usage = calc_total
    elif calc_total > 0:
        total_usage = calc_total
    return u_list, total_usage


def send_smtp_email(sender_email, sender_password, recipient_str, subject, body):
    """統一 SMTP 發信函式，支援逗號與分號多收件人，使用 Port 587 TLS"""
    if not sender_email or not sender_password:
        raise ValueError("發件者信箱或 16 位數應用程式密碼未設定。")

    recipients = [e.strip() for e in re.split(r"[;,]", recipient_str) if e.strip()]
    if not recipients:
        raise ValueError("請至少輸入一組有效的收件者 Email。")

    msg = MIMEMultipart()
    msg["From"] = sender_email.strip()
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    server = smtplib.SMTP("smtp.gmail.com", 587, timeout=15)
    server.ehlo()
    server.starttls()
    server.login(sender_email.strip(), sender_password.replace(" ", ""))
    server.sendmail(sender_email.strip(), recipients, msg.as_string())
    server.quit()


def generate_a4_html_report(dataset, report_date_str):
    """自動生成清晰、高對比彩色的 A4 橫式列印用 HTML 報表（含每月消耗量、學期總消耗量、新增日期與忽略效期標示）"""
    expired_count = 0
    near_exp_count = 0
    low_stock_count = 0
    grand_total_usage = 0
    month_totals = [0, 0, 0, 0, 0, 0]
    rows_html = []

    for idx, item in enumerate(dataset, start=1):
        name = item.get("品名", "")
        unit = item.get("單位", "")
        qty = _to_int(item.get("p7", item.get("p1", 0)))
        safety = _to_int(item.get("安全庫存", 0))
        exp_str = str(item.get("有限期限/數量", "-")).strip() or "-"
        last_date = str(item.get("最後盤點日期", "-")).strip() or "-"
        add_date = str(item.get("新增日期", "-")).strip() or "-"
        ignore_exp = is_ignore_expiry_item(item)

        u_list, item_total_usage = get_usage_summary(item)
        grand_total_usage += item_total_usage
        for i in range(6):
            month_totals[i] += u_list[i]

        exp_status, _ = get_expiry_status(exp_str, ignore_expiry=ignore_exp)
        stock_status = get_stock_status(qty, safety)

        if "效期不限" in exp_status:
            exp_badge = '<span class="badge badge-gray">忽略效期</span>'
            row_class = ""
        elif "已過期" in exp_status:
            expired_count += 1
            exp_badge = f'<span class="badge badge-red">{exp_status}</span>'
            row_class = "row-alert"
        elif "即將到期" in exp_status:
            near_exp_count += 1
            exp_badge = f'<span class="badge badge-orange">{exp_status}</span>'
            row_class = "row-warn"
        else:
            exp_badge = '<span class="badge badge-green">正常</span>'
            row_class = ""

        if "歸零" in stock_status:
            low_stock_count += 1
            stock_badge = '<span class="badge badge-red">歸零</span>'
            if not row_class:
                row_class = "row-alert"
        elif "低於安全庫存" in stock_status:
            low_stock_count += 1
            stock_badge = '<span class="badge badge-yellow">低於安全</span>'
            if not row_class:
                row_class = "row-warn"
        else:
            stock_badge = '<span class="badge badge-green">充足</span>'

        exp_display = exp_str.replace("\n", "<br>")
        u_cells = "".join(f'<td class="text-center num-col">{val}</td>' for val in u_list)

        rows_html.append(f"""
        <tr class="{row_class}">
            <td class="text-center">{idx}</td>
            <td class="text-left bold">{name}</td>
            <td class="text-center">{qty} {unit}</td>
            <td class="text-center">{safety}</td>
            {u_cells}
            <td class="text-center total-col">{item_total_usage}</td>
            <td class="text-center">{stock_badge}</td>
            <td class="text-center">{exp_badge}</td>
            <td class="text-left small">{exp_display}</td>
            <td class="text-center small">{add_date}</td>
            <td class="text-center small">{last_date}</td>
        </tr>
        """)

    table_body = "\n".join(rows_html)
    month_total_cells = "".join(f'<td class="text-center total-row-cell">{t}</td>' for t in month_totals)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<title>北大衛保組衛材盤點與消耗報表 ({report_date_str})</title>
<style>
  @page {{ size: A4 landscape; margin: 10mm 8mm 12mm 8mm; }}
  * {{ box-sizing: border-box; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
  body {{ font-family: "PingFang TC", "Microsoft JhengHei", "Noto Sans TC", sans-serif; color: #1f2937; margin: 0; padding: 0; background: #ffffff; font-size: 10px; }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 3px solid #1e3a8a; padding-bottom: 6px; margin-bottom: 10px; }}
  .header h1 {{ margin: 0; font-size: 18px; color: #1e3a8a; letter-spacing: 1px; }}
  .header .meta {{ text-align: right; font-size: 10px; color: #4b5563; line-height: 1.4; }}
  .summary-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; margin-bottom: 10px; }}
  .card {{ padding: 7px; border-radius: 6px; text-align: center; border: 1px solid #e5e7eb; }}
  .card-blue {{ background: #eff6ff; border-color: #bfdbfe; color: #1e40af; }}
  .card-purple {{ background: #f5f3ff; border-color: #ddd6fe; color: #5b21b6; }}
  .card-red {{ background: #fef2f2; border-color: #fecaca; color: #991b1b; }}
  .card-orange {{ background: #fff7ed; border-color: #fed7aa; color: #9a3412; }}
  .card-yellow {{ background: #fefce8; border-color: #fef08a; color: #854d0e; }}
  .card .num {{ font-size: 17px; font-weight: bold; margin-top: 2px; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 12px; }}
  thead {{ display: table-header-group; }}
  tr {{ page-break-inside: avoid; }}
  th {{ background: #1e3a8a; color: #ffffff; padding: 5px 3px; font-weight: 600; border: 1px solid #1e3a8a; font-size: 9.5px; }}
  th.usage-hdr {{ background: #3730a3; border-color: #3730a3; }}
  th.total-hdr {{ background: #5b21b6; border-color: #5b21b6; }}
  td {{ padding: 4px 3px; border: 1px solid #d1d5db; vertical-align: middle; }}
  tbody tr:nth-child(even) {{ background-color: #f9fafb; }}
  .row-alert {{ background-color: #fef2f2 !important; }}
  .row-warn {{ background-color: #fffbeb !important; }}
  .num-col {{ color: #374151; }}
  .total-col {{ font-weight: bold; color: #5b21b6; background-color: #f5f3ff; }}
  .total-row td {{ background: #e0e7ff !important; font-weight: bold; border-top: 2px solid #1e3a8a; }}
  .total-row-cell {{ color: #1e3a8a; }}
  .text-center {{ text-align: center; }}
  .text-left {{ text-align: left; }}
  .bold {{ font-weight: 600; }}
  .small {{ font-size: 8.5px; line-height: 1.25; }}
  .badge {{ display: inline-block; padding: 2px 5px; border-radius: 10px; font-size: 8.5px; font-weight: bold; white-space: nowrap; }}
  .badge-red {{ background: #dc2626; color: #ffffff; }}
  .badge-orange {{ background: #ea580c; color: #ffffff; }}
  .badge-yellow {{ background: #ca8a04; color: #ffffff; }}
  .badge-green {{ background: #16a34a; color: #ffffff; }}
  .badge-gray {{ background: #6b7280; color: #ffffff; }}
  .footer-sign {{ display: flex; justify-content: space-between; margin-top: 16px; padding-top: 8px; font-size: 11px; page-break-inside: avoid; }}
  .sign-box {{ width: 30%; border-bottom: 1px solid #374151; padding-bottom: 4px; }}
  .print-btn {{ display: block; width: 260px; margin: 10px auto; padding: 9px 14px; background: #1e3a8a; color: #fff; border: none; border-radius: 6px; font-size: 13px; cursor: pointer; font-weight: bold; }}
  @media print {{ .no-print {{ display: none !important; }} }}
</style>
</head>
<body>
  <button class="print-btn no-print" onclick="window.print()">🖨️ 列印 A4 橫式彩色報表 / 另存 PDF</button>
  <div class="header">
    <div><h1>國立臺北大學 衛生保健組 — 衛材盤點、效期與消耗報表</h1></div>
    <div class="meta">
      <div><strong>報表產出日期：</strong>{report_date_str}</div>
      <div><strong>資料來源：</strong>Google 試算表雙向即時系統（三角巾、紙膠帶等免效期品項自動忽略）</div>
    </div>
  </div>
  <div class="summary-grid">
    <div class="card card-blue"><div>總衛材品項</div><div class="num">{len(dataset)} 項</div></div>
    <div class="card card-purple"><div>學期總消耗量</div><div class="num">{grand_total_usage} 件</div></div>
    <div class="card card-red"><div>🔴 已過期</div><div class="num">{expired_count} 項</div></div>
    <div class="card card-orange"><div>🟠 180天內即期</div><div class="num">{near_exp_count} 項</div></div>
    <div class="card card-yellow"><div>⚠️ 低庫存 / 歸零</div><div class="num">{low_stock_count} 項</div></div>
  </div>
  <table>
    <thead>
      <tr>
        <th rowspan="2" style="width: 3%;">#</th>
        <th rowspan="2" style="width: 15%;">衛材品名</th>
        <th rowspan="2" style="width: 6%;">現有庫存</th>
        <th rowspan="2" style="width: 4%;">安全值</th>
        <th colspan="6" class="usage-hdr">每月消耗量</th>
        <th rowspan="2" class="total-hdr" style="width: 6%;">學期總消耗</th>
        <th rowspan="2" style="width: 6%;">庫存狀態</th>
        <th rowspan="2" style="width: 8%;">效期狀態</th>
        <th rowspan="2" style="width: 14%;">有效期限 / 數量</th>
        <th rowspan="2" style="width: 7%;">新增日期</th>
        <th rowspan="2" style="width: 7%;">盤點日期</th>
      </tr>
      <tr>
        <th class="usage-hdr" style="width: 4%;">u1</th>
        <th class="usage-hdr" style="width: 4%;">u2</th>
        <th class="usage-hdr" style="width: 4%;">u3</th>
        <th class="usage-hdr" style="width: 4%;">u4</th>
        <th class="usage-hdr" style="width: 4%;">u5</th>
        <th class="usage-hdr" style="width: 4%;">u6</th>
      </tr>
    </thead>
    <tbody>
      {table_body}
      <tr class="total-row">
        <td colspan="4" class="text-center">各月消耗合計</td>
        {month_total_cells}
        <td class="text-center" style="color: #5b21b6;">{grand_total_usage}</td>
        <td colspan="5"></td>
      </tr>
    </tbody>
  </table>
  <div class="footer-sign">
    <div class="sign-box">盤點人員：</div>
    <div class="sign-box">單位審核：</div>
    <div class="sign-box">主任核章：</div>
  </div>
</body>
</html>"""
    return html
