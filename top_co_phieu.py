import yfinance as yf
import pandas as pd
import requests
from datetime import datetime
from dateutil.relativedelta import relativedelta

# --- 0. CẤU HÌNH CẢNH BÁO TỪ XA (ĐIỆN THOẠI) ---
# Điền Token và Chat ID lấy từ Telegram vào đây để nhận Mệnh lệnh đánh lô qua điện thoại
TELEGRAM_BOT_TOKEN = "8413111353:AAHkuRKOtuUbeQHzUR67qjMP_n5KH5RT2xc" # VD: "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11"
TELEGRAM_CHAT_ID = "5926018037"   # VD: "123456789"

def gui_tin_nhan_telegram(noi_dung):
    """Hàm bắn tín hiệu thẳng về ứng dụng Telegram trên điện thoại"""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return # Nếu học trò chưa điền thì bỏ qua bước này
    
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": noi_dung,
        "parse_mode": "HTML"
    }
    try:
        requests.post(url, data=payload)
    except Exception as e:
        print(f"\n[!] Báo lỗi đường truyền Telegram: {e}")# --- 1. SETTING THE MINDSET (TƯ DUY) ---
# Một "Thợ săn" giỏi không lãng phí đạn vào muông thú ốm yếu.
# Chúng ta chỉ tập trung vào các cổ phiếu có dòng tiền lớn (Smart Money) đang hoạt động.
print("--- HỆ THỐNG 'THỢ SĂN ĐIỂM VÀO' ĐANG KHỞI ĐỘNG ---")
print("Đang quét diện rộng trên thị trường để tìm các 'Siêu Cổ Phiếu' ngắn hạn...\n")

# Danh sách một số mã cổ phiếu tiêu biểu trên HOSE, đại diện cho các nhóm ngành chính
tickers = [
    "HPG.VN", "HSG.VN", "NKG.VN", # Thép
    "SSI.VN", "VND.VN", "VCI.VN", # Chứng khoán
    "VCB.VN", "CTG.VN", "MBB.VN", # Ngân hàng
    "FPT.VN", "MWG.VN", "PNJ.VN", # Bán lẻ, Công nghệ
    "VHM.VN", "VIC.VN", "KDH.VN"  # Bất động sản
]

def lay_co_phieu_manh():
    end_date = datetime.now()
    # Lấy lùi lại 2 tháng để đảm bảo có đủ dữ liệu tính trung bình 20 phiên (MA20)
    start_date = end_date - relativedelta(months=2) 
    
    danh_sach_ket_qua = []
    
    for ticker in tickers:
        print(f"Đang phân tích kỹ thuật mã {ticker}...")
        try:
            stock = yf.Ticker(ticker)
            df = stock.history(start=start_date.strftime('%Y-%m-%d'), end=end_date.strftime('%Y-%m-%d'))
            
            if df.empty or len(df) < 20:
                print(f"  -> {ticker}: Không đủ dữ liệu giao dịch 20 ngày qua.")
                continue
                
            # --- 2. THE METHOD (PHƯƠNG PHÁP LỌC) ---
            # Chỉ báo 1: Giá hiện tại và Giá 20 phiên trước (Đo lường sức mạnh - Momentum 1 tháng)
            gia_hien_tai = df['Close'].iloc[-1]
            gia_20_phien_truoc = df['Close'].iloc[-20]
            
            # Chỉ báo 2: Đường Trung bình động 20 ngày (MA20) - Lằn ranh sinh tử ngắn hạn
            ma20 = df['Close'].rolling(window=20).mean().iloc[-1]
            
            # Tính tỷ lệ tăng/giảm (%) trong tháng qua
            phan_tram_thay_doi = ((gia_hien_tai - gia_20_phien_truoc) / gia_20_phien_truoc) * 100
            
            # Xác định xu hướng cơ bản: Nằm trên MA20 là Uptrend (Kênh giá lên)
            xu_huong = "Uptrend (Tốt)" if gia_hien_tai > ma20 else "Downtrend (Yếu)"
            
            danh_sach_ket_qua.append({
                "Mã CP": ticker,
                "Giá hiện tại (VNĐ)": round(gia_hien_tai, 0),
                "Đường MA20 (VNĐ)": round(ma20, 0),
                "Xung lực 1 tháng (%)": round(phan_tram_thay_doi, 2),
                "Trạng thái Xu hướng": xu_huong
            })
            
        except Exception as e:
            print(f"  -> Lỗi khi tải mã {ticker}: {e}")
            
    # --- Chuyển thành bảng dữ liệu (DataFrame) để xếp hạng ---
    df_results = pd.DataFrame(danh_sach_ket_qua)
    
    # Tiêu chí "MẠNH NHẤT": Phải nằm trong Uptrend VÀ có % tăng trưởng 1 tháng cao nhất
    df_uptrend = df_results[df_results['Trạng thái Xu hướng'] == 'Uptrend (Tốt)'].copy()
    top_manh_nhat = df_uptrend.sort_values(by="Xung lực 1 tháng (%)", ascending=False).head(5)
    
    # --- 3. XUẤT BÁO CÁO (Lưu trữ và theo dõi) ---
    ten_file_bao_cao = f"Bao_Cao_Sức_Mạnh_Cổ_Phiếu_{end_date.strftime('%Y%m%d_%H%M')}.txt"
    with open(ten_file_bao_cao, "w", encoding="utf-8") as f:
        f.write("=" * 60 + "\n")
        f.write(" BÁO CÁO NHẬN ĐỊNH CỔ PHIẾU MẠNH - HỆ THỐNG 'THỢ SĂN' \n")
        f.write("=" * 60 + "\n")
        f.write(f"Thời gian lập báo cáo: {end_date.strftime('%d/%m/%Y %H:%M:%S')}\n\n")
        
        f.write("--- TOP BẢNG XẾP HẠNG CÁC MÃ KHỎE NHẤT VƯỢT MA20 ---\n")
        f.write(top_manh_nhat.to_string(index=False))
        f.write("\n\n" + "-" * 60 + "\n")
        
        f.write("\n[!] BÀI HỌC TỪ MENTOR (HÀNH ĐỘNG):\n")
        f.write("1. TƯ DUY (MINDSET): Mã mạnh nhất bảng KHÔNG PHẢI là mã mua ngay bằng mọi giá. Nó có thể đang rơi vào vùng 'Quá mua' (FOMO).\n")
        f.write("2. CHIẾN LƯỢC VÀO LỆNH: Hãy kiên nhẫn rình mồi. Quan sát các cổ phiếu trong Top này. Chờ khi thị trường chung rung lắc dài hạn, những cổ phiếu này điều chỉnh giảm nhẹ về SÁT đường MA20 với thanh khoản (Volume) cạn kiệt, đó mới là điểm giải ngân an toàn.\n")
        f.write("3. QUẢN TRỊ RỦI RO: Nếu quyết định mua, mức cắt lỗ tuyệt đối là khi Giá đóng cửa thủng (rớt xuống) dưới chính đường MA20 đó, chặn lỗ tối đa 7%!\n")
        
    print(f"\n[THÀNH CÔNG] Dữ liệu đã được bóc tách và lọc hoàn tất!")
    print(f"==> Mời bạn mở file báo cáo tại chi tiết: {ten_file_bao_cao}\n")
    print("Top 3 mã mạnh nhất phát hiện được:")
    print(top_manh_nhat.head(3).to_string(index=False))

    # --- 4. BẮN TÍN HIỆU VỀ ĐIỆN THOẠI ---
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        msg_telegram = "🎯 <b>LỆNH TỪ MENTOR: BÁO CÁO SCAN CỔ PHIẾU MẠNH</b>\n"
        msg_telegram += "=" * 35 + "\n"
        for index, row in top_manh_nhat.iterrows():
            msg_telegram += f"📈 <b>{row['Mã CP'].replace('.VN','')}</b> | Giá: {row['Giá hiện tại (VNĐ)']:,g}\n"
            msg_telegram += f"MA20: {row['Đường MA20 (VNĐ)']:,g} | Xung lực: {row['Xung lực 1 tháng (%)']}%\n"
            msg_telegram += "-" * 35 + "\n"
        msg_telegram += f"<i>Lưu ý của Mentor: Không mua đuổi. Hãy kiên nhẫn chờ Giá điều chỉnh chạm về sát đường MA20 với thanh khoản nhỏ nhen trò!</i>"
        
        gui_tin_nhan_telegram(msg_telegram)
        print("==> 📱 Đã bắn điện tín báo cáo thẳng về Điện thoại (Telegram) của bạn!")
    else:
        print("==> ℹ️ LỜI KHUYÊN MENTOR: Trò hãy cài đặt API Telegram (Bài học tiếp theo) để nhận lệnh di động nhé!")

if __name__ == "__main__":
    lay_co_phieu_manh()
