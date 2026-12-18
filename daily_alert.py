import os
from core import load_data, get_expiry_status, get_stock_status, get_taiwan_today, send_smtp_email


def main():
    today_str = get_taiwan_today().strftime("%Y-%m-%d")
    sender_email = os.environ.get("SENDER_EMAIL", "").strip()
    sender_password = os.environ.get("SENDER_PASSWORD", "").strip()
    recipient_email = os.environ.get("RECIPIENT_EMAIL", "").strip()

    dataset = load_data()
    if not dataset:
        print("⚠️ 未讀取到任何衛材資料，略過寄信。")
        return

    expired_list = []
    near_exp_list = []
    low_stock_list = []

    for item in dataset:
        name = item.get("品名", "未命名")
        qty = item.get("p7", item.get("p1", 0))
        unit = item.get("單位", "")
        safety = item.get("安全庫存", 0)
        exp_str = item.get("有限期限/數量", "-")

        exp_status, _ = get_expiry_status(exp_str)
        stock_status = get_stock_status(qty, safety)

        if "已過期" in exp_status:
            expired_list.append(f"  - {name}：{exp_status}（現有 {qty} {unit}）")
        elif "即將到期" in exp_status:
            near_exp_list.append(f"  - {name}：{exp_status}（現有 {qty} {unit}）")

        if "歸零" in stock_status or "低於安全庫存" in stock_status:
            low_stock_list.append(f"  - {name}：{stock_status}（現有 {qty} {unit}）")

    if not expired_list and not near_exp_list and not low_stock_list:
        print("🎉 所有衛材效期與安全庫存皆正常，今日無需寄送通知。")
        return

    body_lines = [
        f"您好，以下為 {today_str} 北大衛保組衛材自動掃描預警結果：",
        "",
    ]

    if expired_list:
        body_lines.append("【🔴 已過期衛材（請立即下架/報廢）】")
        body_lines.extend(expired_list)
        body_lines.append("")

    if near_exp_list:
        body_lines.append("【🟠 180天內即將到期衛材】")
        body_lines.extend(near_exp_list)
        body_lines.append("")

    if low_stock_list:
        body_lines.append("【⚠️ 低於安全庫存 / 歸零（請評估請購）】")
        body_lines.extend(low_stock_list)
        body_lines.append("")

    body = "\n".join(body_lines)
    subject = f"【衛保組定時預警】{today_str} 衛材效期與安全庫存異常通知"

    try:
        send_smtp_email(sender_email, sender_password, recipient_email, subject, body)
        print(f"✅ 定時預警信件發送成功！收件人：{recipient_email}")
    except Exception as e:
        print(f"❌ 定時寄信失敗：{e}")


if __name__ == "__main__":
    main()
