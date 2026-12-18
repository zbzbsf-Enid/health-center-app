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
    "總使用量", "有限期限/數量", "最後盤點日期"
]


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
                df[col] = "-" if col in ("有限期限/數量", "最後盤點日期") else 0
        df = df[COLUMNS].fillna("")

        values = [df.columns.tolist()] + df.values.tolist()
        ws.clear()
        ws.update(range_name="A1", values=values)
        return True, "已成功雙向同步至 Google 試算表！"
    except Exception as e:
        return False, f"寫回 Google 試算表失敗（已存於本地）：{e}"


def get_expiry_status(exp_str):
    """掃描所有批號行數，找出距離今天最近（最急迫）的效期"""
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
    """自動生成清晰、高對比彩色的 A4 列印用 HTML 報表（含統計卡片、表格與簽核欄）"""
    expired_count = 0
    near_exp_count = 0
    low_stock_count = 0
    rows_html = []

    for idx, item in enumerate(dataset, start=1):
        name = item.get("品名", "")
        unit = item.get("單位", "")
        qty = item.get("p7", item.get("p1", 0))
        safety = item.get("安全庫存", 0)
        exp_str = str(item.get("有限期限/數量", "-")).strip() or "-"
        last_date = str(item.get("最後盤點日期", "-")).strip() or "-"

        exp_status, _ = get_expiry_status(exp_str)
        stock_status = get_stock_status(qty, safety)

        if "已過期" in exp_status:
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
            stock_badge = '<span class="badge badge-red">庫存歸零</span>'
            if not row_class:
                row_class = "row-alert"
        elif "低於安全庫存" in stock_status:
            low_stock_count += 1
            stock_badge = '<span class="badge badge-yellow">低於安全值</span>'
            if not row_class:
                row_class = "row-warn"
        else:
            stock_badge = '<span class="badge badge-green">充足</span>'

        exp_display = exp_str.replace("\n", "<br>")

        rows_html.append(f"""
        <tr class="{row_class}">
            <td class="text-center">{idx}</td>
            <td class="text-left bold">{name}</td>
            <td class="text-center">{qty} {unit}</td>
            <td class="text-center">{safety}</td>
            <td class="text-center">{stock_badge}</td>
            <td class="text-center">{exp_badge}</td>
            <td class="text-left small">{exp_display}</td>
            <td class="text-center small">{last_date}</td>
        </tr>
        """)

    table_body = "\n".join(rows_html)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<title>北大衛保組衛材盤點與效期報表 ({report_date_str})</title>
<style>
  @page {{ size: A4 portrait; margin: 12mm 10mm 14mm 10mm; }}
  * {{ box-sizing: border-box; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
  body {{ font-family: "PingFang TC", "Microsoft JhengHei", "Noto Sans TC", sans-serif; color: #1f2937; margin: 0; padding: 0; background: #ffffff; font-size: 11px; }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 3px solid #1e3a8a; padding-bottom: 8px; margin-bottom: 12px; }}
  .header h1 {{ margin: 0; font-size: 20px; color: #1e3a8a; letter-spacing: 1px; }}
  .header .meta {{ text-align: right; font-size: 11px; color: #4b5563; line-height: 1.5; }}
  .summary-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 14px; }}
  .card {{ padding: 10px; border-radius: 6px; text-align: center; border: 1px solid #e5e7eb; }}
  .card-blue {{ background: #eff6ff; border-color: #bfdbfe; color: #1e40af; }}
  .card-red {{ background: #fef2f2; border-color: #fecaca; color: #991b1b; }}
  .card-orange {{ background: #fff7ed; border-color: #fed7aa; color: #9a3412; }}
  .card-yellow {{ background: #fefce8; border-color: #fef08a; color: #854d0e; }}
  .card .num {{ font-size: 20px; font-weight: bold; margin-top: 2px; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 16px; }}
  thead {{ display: table-header-group; }}
  tr {{ page-break-inside: avoid; }}
  th {{ background: #1e3a8a; color: #ffffff; padding: 7px 5px; font-weight: 600; border: 1px solid #1e3a8a; font-size: 11px; }}
  td {{ padding: 5px 5px; border: 1px solid #d1d5db; vertical-align: middle; }}
  tbody tr:nth-child(even) {{ background-color: #f9fafb; }}
  .row-alert {{ background-color: #fef2f2 !important; }}
  .row-warn {{ background-color: #fffbeb !important; }}
  .text-center {{ text-align: center; }}
  .text-left {{ text-align: left; }}
  .bold {{ font-weight: 600; }}
  .small {{ font-size: 10px; line-height: 1.3; }}
  .badge {{ display: inline-block; padding: 2px 6px; border-radius: 10px; font-size: 9.5px; font-weight: bold; white-space: nowrap; }}
  .badge-red {{ background: #dc2626; color: #ffffff; }}
  .badge-orange {{ background: #ea580c; color: #ffffff; }}
  .badge-yellow {{ background: #ca8a04; color: #ffffff; }}
  .badge-green {{ background: #16a34a; color: #ffffff; }}
  .footer-sign {{ display: flex; justify-content: space-between; margin-top: 24px; padding-top: 10px; font-size: 12px; page-break-inside: avoid; }}
  .sign-box {{ width: 30%; border-bottom: 1px solid #374151; padding-bottom: 4px; }}
  .print-btn {{ display: block; width: 240px; margin: 12px auto; padding: 10px 16px; background: #1e3a8a; color: #fff; border: none; border-radius: 6px; font-size: 14px; cursor: pointer; font-weight: bold; }}
  @media print {{ .no-print {{ display: none !important; }} }}
</style>
</head>
<body>
  <button class="print-btn no-print" onclick="window.print()">🖨️ 列印 A4 彩色報表 / 另存 PDF</button>
  <div class="header">
    <div><h1>國立臺北大學 衛生保健組 — 衛材盤點與效期報表</h1></div>
    <div class="meta">
      <div><strong>報表產出日期：</strong>{report_date_str}</div>
      <div><strong>資料來源：</strong>Google 試算表雙向即時系統</div>
    </div>
  </div>
  <div class="summary-grid">
    <div class="card card-blue"><div>總衛材品項</div><div class="num">{len(dataset)} 項</div></div>
    <div class="card card-red"><div>🔴 已過期</div><div class="num">{expired_count} 項</div></div>
    <div class="card card-orange"><div>🟠 180天內即期</div><div class="num">{near_exp_count} 項</div></div>
    <div class="card card-yellow"><div>⚠️ 低庫存 / 歸零</div><div class="num">{low_stock_count} 項</div></div>
  </div>
  <table>
    <thead>
      <tr>
        <th style="width: 5%;">#</th>
        <th style="width: 24%;">衛材品名</th>
        <th style="width: 11%;">現有庫存</th>
        <th style="width: 7%;">安全值</th>
        <th style="width: 11%;">庫存狀態</th>
        <th style="width: 14%;">效期狀態</th>
        <th style="width: 18%;">有效期限 / 數量</th>
        <th style="width: 10%;">盤點日期</th>
      </tr>
    </thead>
    <tbody>
      {table_body}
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
