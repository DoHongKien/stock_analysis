"""
telegram_bot.py — Chạy nền, lắng nghe lệnh từ Telegram
────────────────────────────────────────────────────────
Cách chạy:  python telegram_bot.py
Dừng:       Ctrl+C

Các lệnh hỗ trợ:
  /clear   — Xóa toàn bộ tin nhắn mà bot đã gửi
  /help    — Xem danh sách lệnh
  /status  — Xem số tin nhắn bot đã gửi
"""

import requests
import json
import os
import time

# ── CẤU HÌNH (lấy từ search_stock_history) ─────────────────────
TELEGRAM_BOT_TOKEN = "8313452720:AAFhiiRTuZv47YC9Qxg_6jU8aZkgoW4ujaQ"
TELEGRAM_CHAT_ID   = "5926018037"

BASE_URL    = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
MSG_ID_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "telegram_msg_ids.json")

POLL_INTERVAL = 2   # giây giữa mỗi lần hỏi Telegram

# ── HELPERS ─────────────────────────────────────────────────────
def load_msg_ids():
    if os.path.exists(MSG_ID_FILE):
        try:
            with open(MSG_ID_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def clear_msg_ids():
    with open(MSG_ID_FILE, "w", encoding="utf-8") as f:
        json.dump([], f)

def send(text, parse_mode="HTML"):
    """Gửi tin nhắn và lưu message_id như bình thường"""
    try:
        r = requests.post(f"{BASE_URL}/sendMessage", data={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": parse_mode,
        }, timeout=10)
        return r.json().get("result", {}).get("message_id")
    except Exception:
        return None

def delete_message(msg_id):
    try:
        requests.post(f"{BASE_URL}/deleteMessage", data={
            "chat_id": TELEGRAM_CHAT_ID,
            "message_id": msg_id,
        }, timeout=10)
    except Exception:
        pass

def get_updates(offset=None):
    params = {"timeout": 30, "allowed_updates": ["message"]}
    if offset is not None:
        params["offset"] = offset
    try:
        r = requests.get(f"{BASE_URL}/getUpdates", params=params, timeout=35)
        return r.json().get("result", [])
    except Exception:
        return []

# ── XỬ LÝ LỆNH ─────────────────────────────────────────────────
def handle_clear(user_msg_id):
    """Xóa toàn bộ tin nhắn bot đã gửi (được lưu trong JSON)"""
    ids = load_msg_ids()
    if not ids:
        send("✅ Không có tin nhắn nào cần xóa.")
        return

    print(f"  → Đang xóa {len(ids)} tin nhắn...")
    deleted = 0
    failed  = 0
    for mid in ids:
        try:
            delete_message(mid)
            deleted += 1
            time.sleep(0.05)   # tránh rate-limit 20 req/s
        except Exception:
            failed += 1

    # Xóa luôn tin /clear của user và thông báo xóa
    delete_message(user_msg_id)
    clear_msg_ids()

    note = f"\n⚠️ {failed} tin không xóa được (đã quá 48h hoặc đã xóa)" if failed else ""
    confirm_id = send(f"🗑️ Đã xóa <b>{deleted}</b> tin nhắn.{note}")
    print(f"  ✅ Xóa xong {deleted} tin. Failed: {failed}")

def handle_status():
    ids = load_msg_ids()
    send(
        f"📊 <b>Trạng thái bot</b>\n"
        f"Tin nhắn đang theo dõi: <b>{len(ids)}</b>\n"
        f"(Gõ /clear để xóa tất cả)"
    )

def handle_help():
    send(
        "🤖 <b>Danh sách lệnh</b>\n\n"
        "/clear  — Xóa toàn bộ tin nhắn bot đã gửi\n"
        "/status — Xem số tin nhắn đang theo dõi\n"
        "/help   — Xem danh sách lệnh này"
    )

# ── POLLING LOOP ────────────────────────────────────────────────
def run(stop_event=None):
    """Chạy vòng lặng nghe. stop_event là threading.Event để dừng từ bên ngoài."""
    print("🤖 Bot Thợ Săn Điểm Vào đang chạy...")
    print(f"   Chat ID: {TELEGRAM_CHAT_ID}")
    print("   Gõ Ctrl+C hoặc đóng GUI để dừng.\n")
    print("   Các lệnh: /clear  /status  /help\n")

    offset = None
    while True:
        # Kiểm tra tín hiệu dừng từ GUI
        if stop_event and stop_event.is_set():
            print("👋 Bot dừng theo yêu cầu GUI.")
            break
        updates = get_updates(offset)
        for upd in updates:
            offset = upd["update_id"] + 1
            msg    = upd.get("message", {})
            text   = msg.get("text", "").strip()
            chat_id = str(msg.get("chat", {}).get("id", ""))
            msg_id  = msg.get("message_id")

            # Chỉ xử lý tin từ đúng chat_id của bạn (bảo mật)
            if chat_id != TELEGRAM_CHAT_ID:
                print(f"  ⚠️ Bỏ qua tin từ chat_id lạ: {chat_id}")
                continue

            print(f"  📩 Nhận: '{text}' (msg_id={msg_id})")

            if text == "/clear":
                handle_clear(msg_id)
            elif text == "/status":
                handle_status()
            elif text in ("/help", "/start"):
                handle_help()
            else:
                # Lệnh không rõ
                send(
                    f"❓ Không hiểu lệnh <code>{text}</code>\n"
                    "Gõ /help để xem danh sách lệnh."
                )

        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("\n👋 Bot đã dừng.")
