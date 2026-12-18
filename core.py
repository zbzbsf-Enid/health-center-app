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
