import os
import datetime
from core import load_data, get_expiry_status, get_stock_status, send_smtp_email

def main():
    sender_email = os.environ.get("SENDER_EMAIL")
    sender_password = os.environ.get("SENDER_PASSWORD")
    recipient_email = os.environ.get("RECIPIENT_EMAIL", "health@mail.ntpu.edu.tw")

    if not sender_email or not sender_password:
        print("❌ 錯誤：尚未在環境變數或 GitHub Secrets 中設定 SENDER_EMAIL 或 SENDER_PASSWORD，終止執行。")
        return

    items_dataset = load_data()
    alert_lines = []

    for item in items_dataset:
        exp_status, _ = get_expiry_status(item.get("有限期限/數量", "-"))
        stock_status = get_stock_status(item.get("p7", 0), item.get("安全庫存", 5))

        if exp_status != "🟢 效期正常" or stock_status != "🟢 庫存充足":
            clean_exp = str(item.get("有限期限/數量", "-")).replace("\n", " / ")
            alert_lines.append(
                f"• {item['品名']} (現存: {item['p7']} {item['單位']})｜{stock_status}｜{exp_status} [批號: {clean_exp}]"
            )

    if not alert_lines:
        print("🎉 所有衛材效期與安全庫存皆正常，今日無需寄送通知。")
        return

    subject = f"【衛保組定時預警】衛材效期與低庫存異常清單 ({datetime.date.today()})"
    body = f"""衛保組同仁/主管 您好：

此信件由排程系統自動掃描寄出。今日檢測之【衛材效期與低庫存異常清單】如下：

{chr(10).join(alert_lines)}

發起時間：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}
國立臺北大學衛生保健組 自動預警系統
"""

    try:
        send_smtp_email(sender_email, sender_password, recipient_email, subject, body)
        print(f"✅ 定時預警信件發送成功！收件人：{recipient_email}")
    except Exception as e:
        print(f"❌ 定時寄信失敗：{e}")

if __name__ == "__main__":
    main()
