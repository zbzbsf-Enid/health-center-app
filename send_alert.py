import os
from datetime import datetime
from core import load_data, send_smtp_email  # 沿用您原本 core.py 的函式

def clean_name(text):
    """將品名中的換行符號替換成空白，避免信件裡折成兩行"""
    return str(text).replace("\n", " ").replace("\r", " ").strip()

def format_section(title, items):
    """組裝單一燈號區塊，把需要用到反斜線的處理都放在 f-string 外面"""
    if not items:
        return ""
    lines = [f"{title}（共 {len(items)} 筆）"]
    for item in items:
        name = clean_name(item.get("品名", ""))
        expiry = item.get("效期", "")
        qty = item.get("數量", "")
        unit = item.get("單位", "")
        days = item.get("剩餘天數")
        
        if days is not None:
            lines.append(f"  - {name} | 效期：{expiry}（剩 {days} 天） | 數量：{qty} {unit}")
        else:
            lines.append(f"  - {name} | 效期：{expiry} | 數量：{qty} {unit}")
    lines.append("")
    return "\n".join(lines)

def main():
    records = load_data()
    if not records:
        print("⚠️ 讀取不到衛材資料，本次略過寄信。")
        return

    today = datetime.now().strftime("%Y-%m-%d")

    # 這裡請依照您原本的篩選條件分類（黑燈 / 紅燈 / 黃燈）
    black_items = [r for r in records if r.get("燈號") == "黑燈"]
    red_items = [r for r in records if r.get("燈號") == "紅燈"]
    yellow_items = [r for r in records if r.get("燈號") == "黃燈"]

    if not (black_items or red_items or yellow_items):
        print(f"{today} 目前無需預警的衛材項目。")
        return

    body_parts = [
        "【北大衛保組】衛材效期（FEFO）與庫存自動預警通知",
        f"掃描日期：{today}",
        "========================================",
        "",
        format_section("⚫ 【黑燈 - 已過期，請立即下架隔離/報廢】", black_items),
        format_section("🔴 【紅燈 - 3 個月內到期，最優先領用/退換】", red_items),
        format_section("⚠️ 【黃燈 - 6 個月內到期，貼色貼優先領用】", yellow_items),
        "請登入衛材管理系統查看完整 FEFO 領用排序：",
        "https://health-center-app-fbgwfmbgerlmbjxkhumqxv.streamlit.app/",
    ]

    body = "\n".join(part for part in body_parts if part is not None)
    subject = f"【衛保組衛材預警】{today} 效期與庫存自動通知"

    send_smtp_email(subject, body)
    print(f"{today} 預警信已成功寄出至：{os.environ.get('RECIPIENT_EMAIL', '***')}")

if __name__ == "__main__":
    main()
