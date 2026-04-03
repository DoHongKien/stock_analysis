import sys
import os
import json
import requests
import yfinance as yf
from datetime import datetime

try:
    import mplfinance as mpf
    HAS_MPF = True
except ImportError:
    HAS_MPF = False

# --- 0. CẤU HÌNH CẢNH BÁO TỪ XA ---
TELEGRAM_BOT_TOKEN = "8313452720:AAFhiiRTuZv47YC9Qxg_6jU8aZkgoW4ujaQ"
TELEGRAM_CHAT_ID = "5926018037"

# File lưu message_id để bot có thể xóa sau
MSG_ID_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "telegram_msg_ids.json")

def _save_msg_id(msg_id):
    """Lưu message_id vào file JSON để /clear dùng sau"""
    try:
        ids = []
        if os.path.exists(MSG_ID_FILE):
            with open(MSG_ID_FILE, "r", encoding="utf-8") as f:
                ids = json.load(f)
        ids.append(msg_id)
        # Giữ tối đa 500 id (tránh file phồng)
        if len(ids) > 500:
            ids = ids[-500:]
        with open(MSG_ID_FILE, "w", encoding="utf-8") as f:
            json.dump(ids, f)
    except Exception:
        pass

def gui_tin_nhan_telegram(noi_dung):
    """Hàm bắn tín hiệu phân tích thẳng về điện thoại. Trả về message_id nếu thành công."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return None
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": noi_dung, "parse_mode": "HTML"}
    try:
        resp = requests.post(url, data=payload)
        data = resp.json()
        msg_id = data.get("result", {}).get("message_id")
        if msg_id:
            _save_msg_id(msg_id)
        return msg_id
    except:
        return None

def gui_anh_telegram(caption, image_path):
    """Hàm bắn ẢNH biểu đồ kết hợp tín hiệu về điện thoại. Trả về message_id nếu thành công."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return None
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "HTML"}
    try:
        with open(image_path, "rb") as image_file:
            files = {"photo": image_file}
            resp = requests.post(url, data=payload, files=files)
        data = resp.json()
        msg_id = data.get("result", {}).get("message_id")
        if msg_id:
            _save_msg_id(msg_id)
        return msg_id
    except Exception as e:
        print("\n[!] Lỗi đứt cáp gửi ảnh Telegram:", e)
        return None

def get_ticker_from_user():
    """Lấy mã cổ phiếu từ người dùng thông qua dòng lệnh hoặc Input"""
    if len(sys.argv) > 1:
        raw_ticker = sys.argv[1].upper()
    else:
        raw_ticker = input("Nhập mã cổ phiếu bạn muốn phân tích (VD: HPG, SSI, FPT): ").strip().upper()
    
    if not raw_ticker:
        print("\n[!] CẢNH BÁO MENTOR: Bạn chưa chọn mục tiêu. Không có mục tiêu, không thể săn mồi. Thoát!")
        sys.exit(1)
    return raw_ticker

def fetch_data(raw_ticker):
    """Lấy dữ liệu giá cổ phiếu từ Yahoo Finance (Real-time update)"""
    ticker_symbol = f"{raw_ticker}.VN" if not raw_ticker.endswith(".VN") else raw_ticker
    print(f"Đang truy xuất dữ liệu giá của cổ phiếu {raw_ticker} trong 6 tháng qua...\n")
    
    code_stock = yf.Ticker(ticker_symbol)
    try:
        historical_data = code_stock.history(period="6mo")
        if historical_data.empty:
            print(f"\n[!] CẢNH BÁO: Lưới rỗng! Không tìm thấy dữ liệu cho '{ticker_symbol}'. Vui lòng kiểm tra lại mã.")
            sys.exit(1)
        return historical_data
    except Exception as e:
        print("Hệ thống tải dữ liệu gặp sự cố. Lỗi chi tiết:", e)
        sys.exit(1)

def filter_levels(levels, threshold=0.04):
    """Bộ lọc loại bỏ nhiễu các đường Hỗ trợ/Kháng cự quá gần nhau"""
    levels = sorted(levels.dropna().unique())
    filtered = []
    for l in levels:
        if not filtered or abs(l - filtered[-1]) / filtered[-1] > threshold:
            filtered.append(l)
    return filtered

def analyze_support_resistance(historical_data, window=10):
    """Phân tích các ngưỡng hỗ trợ (xanh) và kháng cự (đỏ) cục bộ"""
    local_mins = historical_data['Low'][historical_data['Low'] == historical_data['Low'].rolling(window=window, center=True).min()]
    local_maxs = historical_data['High'][historical_data['High'] == historical_data['High'].rolling(window=window, center=True).max()]
    
    support_lines = filter_levels(local_mins, 0.04)
    resistance_lines = filter_levels(local_maxs, 0.04)
    
    min_abs = historical_data['Low'].min()
    max_abs = historical_data['High'].max()
    
    if not any(abs(l - min_abs)/min_abs < 0.02 for l in support_lines): 
        support_lines.append(min_abs)
    if not any(abs(l - max_abs)/max_abs < 0.02 for l in resistance_lines): 
        resistance_lines.append(max_abs)
        
    return support_lines, resistance_lines, min_abs, max_abs

def is_hammer(row):
    """Nhận diện mẫu nến búa rút chân đảo chiều"""
    body = abs(row['Close'] - row['Open'])
    lower_shadow = min(row['Open'], row['Close']) - row['Low']
    upper_shadow = row['High'] - max(row['Open'], row['Close'])
    if body > 0 and lower_shadow > 2 * body and upper_shadow < body:
        return row['Low'] * 0.98
    return float('nan')

def generate_recent_sessions_message(raw_ticker, historical_data, n=10):
    """Format vertical card — mỗi phiên 2 dòng, đọc dọc thoải mái trên mobile Telegram"""
    import math
    df = historical_data[['Open', 'High', 'Low', 'Close', 'Volume']].tail(n).copy()
    df['%Change'] = df['Close'].pct_change() * 100

    # Lấy ngày cuối làm tiêu đề
    try:
        latest_date = df.index[-1].strftime("%d/%m/%Y")
    except Exception:
        latest_date = str(df.index[-1])[:10]

    msg = f"📋 <b>{n} PHIÊN GẦN NHẤT — {raw_ticker}</b>  <i>(đến {latest_date})</i>\n"
    msg += "─" * 30 + "\n\n"

    # Duyệt từ mới nhất → cũ nhất cho dễ đọc
    rows = list(df.iterrows())[::-1]
    for idx, row in rows:
        try:
            date_str = idx.strftime("%d/%m/%Y")
        except Exception:
            date_str = str(idx)[:10]

        pct = row["%Change"]
        if math.isnan(pct):
            chg_txt = "—"
            emoji   = "⚪"
        elif pct > 0:
            chg_txt = f"▲ {pct:.2f}%"
            emoji   = "🟢"
        elif pct < 0:
            chg_txt = f"▼ {abs(pct):.2f}%"
            emoji   = "🔴"
        else:
            chg_txt = f"→ 0.00%"
            emoji   = "⚪"

        vol_m = row["Volume"] / 1_000_000   # triệu cp

        # Dòng 1: ngày + emoji + % thay đổi + giá đóng (nổi bật)
        msg += (
            f"{emoji} <b>{date_str}</b>  {chg_txt}  "
            f"│ Đóng: <b>{row['Close']:,.0f}</b>\n"
        )
        # Dòng 2: O / H / L / Volume (thụt vào cho dễ phân biệt)
        msg += (
            f"   Mở: {row['Open']:,.0f} │ "
            f"Cao: {row['High']:,.0f} │ "
            f"Thấp: {row['Low']:,.0f} │ "
            f"KL: {vol_m:.2f}M\n\n"
        )

    msg = msg.rstrip("\n")
    return msg

def generate_trading_plan(raw_ticker, historical_data, ht_gan_nhat, kc_gan_nhat, hammer_markers):
    """Lập Kế Hoạch Giao Dịch và Lời Khuyên Đầu Tư của Mentor"""
    latest_close = historical_data['Close'].iloc[-1]
    avg_vol_20 = historical_data['Volume'].rolling(20).mean().iloc[-1]
    last_vol = historical_data['Volume'].iloc[-1]
    
    vol_dot_bien = last_vol >= 1.5 * avg_vol_20
    co_nen_bua = hammer_markers.notna().iloc[-1]
    
    msg = f"🔭 <b>BÁO CÁO DÒ ĐƯỜNG MÃ: {raw_ticker}</b>\n"
    msg += "=" * 35 + "\n"
    msg += f"Giá hiện tại: <b>{latest_close:,.0f} VNĐ</b>\n\n"
    
    msg += f"📉 Bệ đỡ (Hỗ trợ) gần nhất: {ht_gan_nhat:,.0f} VNĐ\n"
    msg += f"📈 Lực cản (Kháng cự) gần nhất: {kc_gan_nhat:,.0f} VNĐ\n"
    
    if co_nen_bua:
        msg += f"\n🔥 <b>[TÍN HIỆU KỸ THUẬT]: ĐÃ PHÁT HIỆN NẾN BÚA TẠI PHIÊN HÔM NAY!</b>\n"
    if vol_dot_bien:
        msg += f"💥 <b>[DÒNG TIỀN ĐỘT BIẾN]: Khối lượng giao dịch vọt lên gấp 1.5 lần trung bình.</b>\n"
        
    msg += "\n💡 <b>LỜI KHUYÊN HÀNH ĐỘNG (MENTOR):</b>\n"
    
    if (latest_close - ht_gan_nhat) / ht_gan_nhat <= 0.03:
        if co_nen_bua:
            msg += "🟢 <b>MUA THĂM DÒ 30%:</b> Giá lùi về bệ đỡ + Nến Búa xuất hiện! Đã tới điểm mai phục, cho phép mở vị thế.\n"
        elif vol_dot_bien and latest_close < historical_data['Open'].iloc[-1]:
            msg += "🔴 <b>KHÔNG BẮT DAO RƠI:</b> Chạm mốc Hỗ trợ nhưng Vol xả quá rát. Xác suất thủng đáy cực cao!\n"
        else:
            msg += "🟡 <b>ĐƯA VÀO TẦM NGẮM:</b> Giá đang tiếp cận Hỗ trợ nhưng chưa có dòng tiền xác nhận. Cấm mua sớm vội!\n"
    elif latest_close >= kc_gan_nhat and (latest_close - kc_gan_nhat) / kc_gan_nhat <= 0.03:
        if vol_dot_bien:
            msg += "🚀 <b>ĐIỂM NỔ (MUA GIA TĂNG 50%):</b> Giá đã vượt Cản cứng kết hợp DÒNG TIỀN CHỬA. Phiên Breakout chuẩn!\n"
        else:
            msg += "⚠️ <b>CẨN THẬN BULL TRAP:</b> Vượt Kháng cự nhưng KHÔNG CÓ VOLUME lớn ủng hộ. Rất dễ bị xả ngược lại!\n"
    else:
        msg += "⏸️ <b>NO ACTION (NGỒI QUAN SÁT):</b> Mệnh giá đang lơ lửng chênh vênh, tỷ lệ Lợi nhuận/Rủi ro quá thấp.\n"
        
    msg += "\n🎯 <b>KẾ HOẠCH GIAO DỊCH (TRADING PLAN):</b>\n"
    msg += f"👉 <b>Vùng chờ mua (Entry):</b> Mật phục quanh {ht_gan_nhat:,.0f} - {ht_gan_nhat*1.02:,.0f} VNĐ\n"
    msg += f"✂️ <b>Cắt lỗ tuyệt đối (Stop Loss):</b> Bấm nút bán khi lủng {ht_gan_nhat*0.95:,.0f} VNĐ (-5% từ Hỗ trợ)\n"
    msg += f"💰 <b>Chốt lời kỳ vọng (Take Profit):</b> Trả hàng quanh {kc_gan_nhat*0.98:,.0f} VNĐ (Trước Kháng cự 2%)\n"
    
    rr_risk = ht_gan_nhat - (ht_gan_nhat * 0.95)
    rr_reward = (kc_gan_nhat * 0.98) - ht_gan_nhat
    ty_le_rr = rr_reward / rr_risk if rr_risk > 0 else 0
    if ty_le_rr >= 2:
        msg += f"⚖️ <b>Tỷ lệ Risk/Reward:</b> 1:{ty_le_rr:.1f} (Kèo RẤT THƠM!)\n"
    else:
        msg += f"⚖️ <b>Tỷ lệ Risk/Reward:</b> 1:{ty_le_rr:.1f} (Kèo Xấu, rủi ro > lợi nhuận!)\n"
        
    msg += f"\n<i>Bản đồ tác chiến đính kèm phía dưới ⬇️</i>"
    return msg

def visualize_and_notify(raw_ticker, historical_data, support_lines, resistance_lines, hammer_markers):
    """Trực quan hóa và xuất dữ liệu ra file ảnh tạm"""
    all_lines = support_lines + resistance_lines
    line_colors = ['blue'] * len(support_lines) + ['red'] * len(resistance_lines)
    
    apds = []
    if hammer_markers.notna().any():
        apds.append(mpf.make_addplot(hammer_markers, type='scatter', markersize=100, marker='^', color='orange'))

    # Style
    mc = mpf.make_marketcolors(up='g', down='r', inherit=True)
    s  = mpf.make_mpf_style(marketcolors=mc, gridstyle=':', y_on_right=False)
    
    plot_kwargs = {
        'type': 'candle',
        'style': s,
        'title': f'Biểu Đồ Theo Dõi {raw_ticker}\n(Tự động kẻ {len(support_lines)} Hỗ trợ xanh & {len(resistance_lines)} Kháng cự đỏ)',
        'ylabel': 'Giá (VNĐ)',
        'volume': True,
        'ylabel_lower': 'Khối Lượng',
        'hlines': dict(hlines=all_lines, colors=line_colors, linestyle='--', linewidths=1.5, alpha=0.5),
        'returnfig': True
    }
    if apds:
        plot_kwargs['addplot'] = apds
        
    fig, axlist = mpf.plot(historical_data, **plot_kwargs)
    ax = axlist[0]
    
    for line in support_lines:
        ax.text(0, line, f' {line:,.0f}', transform=ax.get_yaxis_transform(),
                va='bottom', ha='left', color='blue', fontsize=9, fontweight='bold')
    for line in resistance_lines:
        ax.text(0, line, f' {line:,.0f}', transform=ax.get_yaxis_transform(),
                va='bottom', ha='left', color='red', fontsize=9, fontweight='bold')

    image_filename = f"chart_{raw_ticker}_temp.png"
    fig.savefig(image_filename, bbox_inches='tight', dpi=150)
    return fig, image_filename

def main():
    print("--- KHỞI ĐỘNG HỆ THỐNG 'THỢ SĂN ĐIỂM VÀO' (BẢN REFACTOR) ---")
    raw_ticker = get_ticker_from_user()
    historical_data = fetch_data(raw_ticker)
    
    # In dữ liệu cơ bản ra Terminal
    print("BẢNG ĐIỆN TỬ - 10 PHIÊN GIAO DỊCH GẦN NHẤT:")
    print("-" * 75)
    print(historical_data[['Open', 'High', 'Low', 'Close', 'Volume']].tail(10))
    print("-" * 75)
    
    latest_close = historical_data['Close'].iloc[-1]
    print(f"\n[!] LỜI NHẮC MENTOR: Mức giá đóng cửa ngày gần nhất của {raw_ticker} là: {latest_close:,.0f} VNĐ.")
    
    if HAS_MPF:
        print("\nĐang phân tích Thuật toán Kỹ thuật và mốc thời điểm...")
        support_lines, resistance_lines, min_abs, max_abs = analyze_support_resistance(historical_data)
        
        ht_gan_nhat = max([s for s in support_lines if s <= latest_close], default=min_abs)
        kc_gan_nhat = min([r for r in resistance_lines if r >= latest_close], default=max_abs)
        
        hammer_markers = historical_data.apply(is_hammer, axis=1)
        
        msg = generate_trading_plan(raw_ticker, historical_data, ht_gan_nhat, kc_gan_nhat, hammer_markers)
        fig, image_filename = visualize_and_notify(raw_ticker, historical_data, support_lines, resistance_lines, hammer_markers)
        
        if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            # 1️⃣ Gửi bảng phiên gần nhất trước
            sessions_msg = generate_recent_sessions_message(raw_ticker, historical_data, n=10)
            gui_tin_nhan_telegram(sessions_msg)
            print("\n==> 📊 Bảng 10 phiên gần nhất đã được gửi về Telegram!")
            # 2️⃣ Gửi kế hoạch giao dịch + ảnh biểu đồ
            gui_anh_telegram(msg, image_filename)
            print("==> 📱 Báo cáo kèm ẢNH BIỂU ĐỒ TÁC CHIẾN đã được đánh đi về Telegram!")
            
        if os.path.exists(image_filename):
            try:
                os.remove(image_filename)
            except:
                pass
                
        # Hiển thị Panel đồ thị GUI UI Interactive
        mpf.show()
    else:
        print("\n[!] LỜI KHUYÊN MENTOR: Vui lòng cài đặt thư viện để xem biểu đồ: pip install mplfinance")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[!] Hệ thống Thợ Săn đã tắt theo yêu cầu của bạn.")
        sys.exit(0)
