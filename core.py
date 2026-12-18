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

    # 1. 優先檢查環境變數（供 GitHub Actions 使用）
    env_json = os.environ.get("GCP_SERVICE_ACCOUNT_JSON")
    if env_json:
        try:
            creds_dict = json.loads(env_json)
        except Exception:
            pass

    # 2. 若無環境變數，嘗試從 Streamlit Secrets 讀取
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
                # 同步一份到本地當快取備份
                save_local_backup(records)
                return records
    except Exception as e:
        print(f"⚠️ 讀取 Google 試算表失敗，改用本地備份：{e}")

    # 本地備份讀取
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

        # 將 list of dict 轉成 DataFrame 並對齊欄位
        df = pd.DataFrame(dataset)
        for col in COLUMNS:
            if col not in df.columns:
                df[col] = "-" if col in ("有限期限/數量", "最後盤點日期") else 0
        df = df[COLUMNS].fillna("")

        # 清空並覆蓋寫回試算表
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

    lines = str(exp_str).strip().split('\n')
    min_diff_days = 99999
    today = pd.to_datetime(get_taiwan_today())

    for line in lines:
        date_part = line.split('/')[0].strip()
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

    recipients = [e.strip() for e in re.split(r'[;,]', recipient_str) if e.strip()]
    if not recipients:
        raise ValueError("請至少輸入一組有效的收件者 Email。")

    msg = MIMEMultipart()
    msg['From'] = sender_email.strip()
    msg['To'] = ", ".join(recipients)
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain', 'utf-8'))

    server = smtplib.SMTP('smtp.gmail.com', 587, timeout=15)
    server.ehlo()
    server.starttls()
    server.login(sender_email.strip(), sender_password.replace(" ", ""))
    server.sendmail(sender_email.strip(), recipients, msg.as_string())
    server.quit()
