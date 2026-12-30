import os
from core import (
    load_data,
    get_stock_status,
    get_fefo_summary_rows,
    get_taiwan_today,
    send_smtp_email,
)


def main():
    today = get_taiwan_today()
    dataset = load_data()

    if not dataset:
        print("⚠️ 讀取不到衛材資料，本次略過寄信。")
        return

    # 1. 取得 FEFO 批號排序，找出黑/紅/黃燈
    fefo_rows = get_fefo_summary_rows(dataset)
    black_items = [r for r in fefo_rows if "黑燈" in r["效期燈號"]]
    red_items = [r for r in fefo_rows if "紅燈" in r["效期燈號"]]
    yellow_items = [r for r in fefo_rows if "黃燈" in r["效期燈號"]]

    # 2. 找出庫存歸零或低於安全庫存的品項
    low_stock_items = []
    for item in dataset:
        name = item.get("品名", "").strip()
        qty = item.get("p7", item.get("p4", item.get("p1", 0)))
        safety = item.get("安全庫存", 0)
        unit = item.get("單位", "")
        stock_status = get_stock_status(qty, safety)
        if "歸零" in stock_status or "低於安全庫存" in stock_status:
            low_stock_items.append(f"- {name}｜目前庫存：{qty} {unit}（{stock_status}）")

    # 沒有任何異常就不寄信
    if not (black_items or red_items or yellow_items or low_stock_items):
        print(f"✅ {today} 檢查完畢：所有衛材效期與庫存皆正常，不需寄信。")
        return

    # 3. 組合信件內容
    lines = [
        "【北大衛保組】衛材效期 (FEFO) 與庫存自動預警通知",
        f"掃描日期：{today}",
        "=" * 42,
        "",
    ]

    if black_items:
        lines.append(f"⚫ 【黑燈 - 已過期，請立即下架隔離/報廢】（共 {len(black_items)} 筆）")
        for r in black_items:
            lines.append(f"  - {r['品名']}｜效期：{r['有效日期']}｜數量：{r['批號數量']}")
        lines.append("")

    if red_items:
        lines.append(f"🔴 【紅燈 - 3個月內到期，最優先領用/退換】（共 {len(red_items)} 筆）")
        for r in red_items:
            lines.append(f"  - {r['品名']}｜效期：{r['有效日期']}（剩 {r['剩餘天數']} 天）｜數量：{r['批號數量']}")
        lines.append("")

    if yellow_items:
        lines.append(f"⚠️ 【黃燈 - 6個月內到期，貼色貼優先領用】（共 {len(yellow_items)} 筆）")
        for r in yellow_items:
            lines.append(f"  - {str(item['品名']).replace('\n', ' ')} | 效期：{item['效期']} | 數量：{item['數量']}")
        lines.append("")

    if low_stock_items:
        lines.append(f"⚠️ 【低庫存 / 歸零提醒】（共 {len(low_stock_items)} 項）")
        lines.extend(low_stock_items)
        lines.append("")

    lines.append("請登入衛材管理系統查看完整 FEFO 領用排序：")
    lines.append("https://health-center-app-fbgwfmbgerlmbjxkhumqxv.streamlit.app/")

    body = "\n".join(lines)
    subject = f"【衛保組衛材預警】過期{len(black_items)} / 3個月內{len(red_items)} / 6個月內{len(yellow_items)} / 低庫存{len(low_stock_items)} ({today})"

    sender_email = os.environ.get("SENDER_EMAIL", "").strip()
    sender_password = os.environ.get("SENDER_PASSWORD", "").strip()
    recipient_email = os.environ.get("RECIPIENT_EMAIL", "").strip()

    send_smtp_email(sender_email, sender_password, recipient_email, subject, body)
    print(f"📨 {today} 預警信已成功寄出至：{recipient_email}")


if __name__ == "__main__":
    main()
