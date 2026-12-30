name: Daily Stock & Expiry Alert

on:
  schedule:
    # 台灣時間 (UTC+8) 每週一 09:00 = UTC 週一 01:00
    # 若想改成「每天」早上 09:00，請把下面的 1 改成 * ： '0 1 * * *'
    - cron: '0 1 * * 1'
  workflow_dispatch:  # 允許在 GitHub 網頁手動按「Run workflow」立即測試

jobs:
  send-alert:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Install dependencies
        run: |
          pip install pandas gspread google-auth

      - name: Run alert script
        env:
          GCP_SERVICE_ACCOUNT_JSON: ${{ secrets.GCP_SERVICE_ACCOUNT_JSON }}
          SENDER_EMAIL: ${{ secrets.SENDER_EMAIL }}
          SENDER_PASSWORD: ${{ secrets.SENDER_PASSWORD }}
          RECIPIENT_EMAIL: ${{ secrets.RECIPIENT_EMAIL }}
        run: python send_alert.py
