import os
from datetime import datetime, date
from core import load_data, send_smtp_email, is_ignore_expiry_item


def clean_text(text):
    """將文字中的換行符號替換成空白，避免信件裡折成兩行"""
    return str(text).replace("\n", " ").replace("\r", " ").strip()


def parse_expiry_date(raw_value):
    """相容常見的日期格式（YYYY-MM-DD, YYYY/MM/DD 等）"""
    if not raw_value:
        return None
    s = str(raw_value).strip().split(" ")[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def format_section(title, items, show_days=True):
    """組裝單一燈號區塊（所有反斜線處理都在 f-string 外面，相容所有 Python 版本）"""
    if not items:
        return ""
    lines = [f"{title}（共 {len(items)} 筆）"]
    for item, exp_date, days_left in items:
        name = clean_text(item.get("品名", ""))
        qty = clean_text(item.get("數量", ""))
        unit = clean_text(item.get("單位", ""))
        qty_str = f"{qty} {unit}".strip()
        exp_str = exp_date.strftime("%Y-%m-%d")

        if show_days:
            lines.append(f"  - {name} | 效期：{exp_str}（剩 {days_left} 天） | 數量：{qty_str}")
        else:
            lines.append(f"  - {name} | 效期：{exp_str} | 數量：{qty_str}")
    lines.append("")
    return "\n".join(lines)


def main():
    records = load_data()
    if not records:
        print("⚠️ 讀取不到衛材資料，本次略過寄信。")
        return

    # 除錯用：印出試算表實際欄位名稱與第一筆資料
    print("試算表實際欄位名稱：", list(records[0].keys()))
    print("第一筆資料範例：", records[0])

    today = date.today()
    today_str = today.strftime("%Y-%m-%d")

    black_items = []   # 已過期 (< 0 天)
    red_items = []     # 3 個月內到期 (0 ~ 90 天)
    yellow_items = []  # 6 個月內到期 (91 ~ 180 天)

    for item in records:
        # 跳過設定為忽略效期的衛材
        if is_ignore_expiry_item(item):
            continue

        # 跳過數量為 0 或空的項目
        raw_qty = str(item.get("數量", "")).strip()
        try:
            if raw_qty == "" or float(raw_qty) <= 0:
                continue
        except ValueError:
            pass

        exp_date = parse_expiry_date(item.get("效期"))
        if not exp_date:
            continue

        days_left = (exp_date - today).days

        if days_left < 0:
            black_items.append((item, exp_date, days_left))
        elif days_left <= 90:
            red_items.append((item, exp_date, days_left))
        elif days_left <= 180:
            yellow_items.append((item, exp_date, days_left))

    # 依照到期日由近到遠排序（FEFO）
    black_items.sort(key=lambda x: x[1])
    red_items.sort(key=lambda x: x[1])
    yellow_items.sort(key=lambda x: x[1])

    if not (black_items or red_items or yellow_items):
        print(f"{today_str} 目前無需預警的衛材項目。")
        return

    body_parts = [
        "【北大衛保組】衛材效期（FEFO）與庫存自動預警通知",
        f"掃描日期：{today_str}",
        "========================================",
        "",
        format_section("⚫ 【黑燈 - 已過期，請立即下架隔離/報廢】", black_items, show_days=False),
        format_section("🔴 【紅燈 - 3 個月內到期，最優先領用/退換】", red_items, show_days=True),
        format_section("⚠️ 【黃燈 - 6 個月內到期，貼色貼優先領用】", yellow_items, show_days=True),
        "請登入衛材管理系統查看完整 FEFO 領用排序：",
        "https://health-center-app-fbgwfmbgerlmbjxkhumqxv.streamlit.app/",
    ]

    body = "\n".join(part for part in body_parts if part is not None)
    subject = f"【衛保組衛材預警】{today_str} 效期與庫存自動通知"

    send_smtp_email(subject, body)
    print(f"{today_str} 預警信已成功寄出至：{os.environ.get('RECIPIENT_EMAIL', '***')}")


if __name__ == "__main__":
    main()
