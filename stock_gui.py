"""
Thợ Săn Điểm Vào — GUI
Toàn bộ nội dung nằm trong 1 scrollable canvas duy nhất.
"""
import tkinter as tk
from tkinter import ttk
import threading, sys, os, io, queue, json
from datetime import datetime, timedelta
import math

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
os.chdir(SCRIPT_DIR)

PORTFOLIO_FILE = os.path.join(SCRIPT_DIR, "portfolio.json")
ENTRY_COLOR    = "#a371f7"   # màu tím cho đường vào lệnh

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

from search_stock_history import (
    fetch_data, analyze_support_resistance, is_hammer,
    generate_trading_plan, gui_anh_telegram, gui_tin_nhan_telegram,
    generate_recent_sessions_message,
    TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, HAS_MPF,
)

# Import bot polling để chạy ngầm trong GUI
try:
    from telegram_bot import run as _bot_run
    BOT_AVAILABLE = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
except ImportError:
    _bot_run      = None
    BOT_AVAILABLE = False

# ── THEME ─────────────────────────────────────────────────────
BG       = "#0d1117"
BG_CARD  = "#161b22"
BG_ENTRY = "#21262d"
BORDER   = "#30363d"
ACCENT   = "#58a6ff"
GREEN    = "#3fb950"
RED      = "#f85149"
GOLD     = "#d29922"
ORANGE   = "#f0883e"
TEXT     = "#e6edf3"
TEXT_DIM = "#8b949e"

# ── THEME DICTS ───────────────────────────────────────────
DARK_THEME  = dict(BG="#0d1117", BG_CARD="#161b22", BG_ENTRY="#21262d",
                   BORDER="#30363d", TEXT="#e6edf3", TEXT_DIM="#8b949e")
LIGHT_THEME = dict(BG="#f6f8fa", BG_CARD="#ffffff", BG_ENTRY="#eaeef2",
                   BORDER="#d0d7de", TEXT="#1f2328", TEXT_DIM="#57606a")

# ── QUEUES ────────────────────────────────────────────────────
log_q   = queue.Queue()
chart_q = queue.Queue()

# ── VOLUME TOOLTIP ───────────────────────────────────────────
class VolumeTooltip:
    LEVELS = [
        ("🔴", "Rất thấp",    "< x0.5",       0.0,  0.5),
        ("🟡", "Thấp",        "x0.5 – x0.8",  0.5,  0.8),
        ("⚪", "Bình thường", "x0.8 – x1.2",  0.8,  1.2),
        ("🟢", "Cao",         "x1.2 – x2.0",  1.2,  2.0),
        ("🚀", "Đột biến",    "> x2.0",        2.0, 999),
    ]

    def __init__(self, card_frame, label_widget, app):
        self.app = app
        self.tip = None
        for w in (card_frame, label_widget):
            w.bind("<Enter>", self.show, add="+")
            w.bind("<Leave>", self.hide, add="+")
        self._ref = card_frame  # dùng để tính toạ độ popup

    def show(self, event=None):
        if self.tip:
            return
        ratio  = getattr(self.app, "_vol_ratio",  0)
        ticker = getattr(self.app, "_cur_ticker", "—")
        x = self._ref.winfo_rootx()
        y = self._ref.winfo_rooty() + self._ref.winfo_height() + 6

        self.tip = tw = tk.Toplevel(self._ref)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.configure(bg=BORDER)

        outer = tk.Frame(tw, bg=BG_CARD, padx=10, pady=8)
        outer.pack(padx=1, pady=1)

        # Header
        hdr = dict(font=("Segoe UI", 9, "bold"), fg=TEXT_DIM,
                   bg=BG_ENTRY, padx=14, pady=5)
        tk.Label(outer, text="Mức",   **hdr).grid(row=0, column=0, sticky="ew", padx=(0,2), pady=(0,4))
        tk.Label(outer, text="Ngưỡng",**hdr).grid(row=0, column=1, sticky="ew", padx=(0,2), pady=(0,4))
        tk.Label(outer, text=f"{ticker} hôm nay  (x{ratio:.1f})", **hdr
                 ).grid(row=0, column=2, sticky="ew", pady=(0,4))

        for r, (icon, name, rng, lo, hi) in enumerate(self.LEVELS, 1):
            active = lo <= ratio < hi
            bg = "#1c2733" if active else BG_CARD
            fg = TEXT      if active else TEXT_DIM
            hl = ACCENT    if active else bg
            tk.Label(outer, text=f"{icon}  {name}",
                     font=("Segoe UI", 9), fg=fg, bg=bg,
                     padx=14, pady=4, anchor="w"
                     ).grid(row=r, column=0, sticky="ew", padx=(0,2), pady=1)
            tk.Label(outer, text=rng,
                     font=("Consolas", 9), fg=fg, bg=bg,
                     padx=14, pady=4, anchor="center"
                     ).grid(row=r, column=1, sticky="ew", padx=(0,2), pady=1)
            tk.Label(outer, text="← đang ở đây" if active else "",
                     font=("Segoe UI", 9, "italic"), fg=hl, bg=bg,
                     padx=14, pady=4, anchor="w"
                     ).grid(row=r, column=2, sticky="ew", pady=1)

    def hide(self, event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


# ── R/R TOOLTIP ───────────────────────────────────────────
class RRTooltip:
    def __init__(self, card_frame, label_widget, app):
        self.app = app; self.tip = None
        self._ref = card_frame
        for w in (card_frame, label_widget):
            w.bind("<Enter>", self.show, add="+")
            w.bind("<Leave>", self.hide, add="+")

    def show(self, event=None):
        if self.tip: return
        d = getattr(self.app, "_rr_data", {})
        if not d: return

        ht, kc, close, rr = d["ht"], d["kc"], d["close"], d["rr"]
        entry      = ht
        stop       = ht * 0.95
        risk       = entry - stop
        target     = kc * 0.98
        reward     = target - entry
        ok         = rr >= 2

        x = self._ref.winfo_rootx()
        y = self._ref.winfo_rooty() + self._ref.winfo_height() + 6

        self.tip = tw = tk.Toplevel(self._ref)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.configure(bg=BORDER)

        outer = tk.Frame(tw, bg=BG_CARD, padx=14, pady=10)
        outer.pack(padx=1, pady=1)

        def row(r, a, b, fg_a=None, fg_b=None, bold_b=False):
            tk.Label(outer, text=a, font=("Segoe UI", 9),
                     fg=fg_a or TEXT_DIM, bg=BG_CARD,
                     anchor="w", padx=4, pady=2
                     ).grid(row=r, column=0, sticky="w")
            tk.Label(outer, text=b,
                     font=("Segoe UI", 9, "bold" if bold_b else "normal"),
                     fg=fg_b or TEXT, bg=BG_CARD,
                     anchor="w", padx=4, pady=2
                     ).grid(row=r, column=1, sticky="w")

        # Title
        tk.Label(outer, text="📐  Cách tính Risk / Reward",
                 font=("Segoe UI", 10, "bold"), fg=ACCENT, bg=BG_CARD,
                 pady=4).grid(row=0, column=0, columnspan=2, sticky="w")

        ttk.Separator(outer, orient="horizontal"
                      ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=4)

        row(2,  "📌 Điểm vào lệnh (Hỗ trợ):",  f"{entry:,.0f} VNĐ")
        row(3,  "🛑 Cắt lỗ (−95% HT):",          f"{stop:,.0f} VNĐ",  None, RED)
        row(4,  "▼ Risk:",                       f"{risk:,.0f} VNĐ/CP",  None, RED,  True)

        tk.Label(outer, text="", bg=BG_CARD).grid(row=5, column=0)  # spacer

        row(6,  "🎯 Mục tiêu chốt lời (KC−22%):", f"{target:,.0f} VNĐ",  None, GREEN)
        row(7,  "▲ Reward:",                    f"{reward:,.0f} VNĐ/CP", None, GREEN, True)

        ttk.Separator(outer, orient="horizontal"
                      ).grid(row=8, column=0, columnspan=2, sticky="ew", pady=6)

        row(9,  "Công thức:",
                f"R/R = Reward ÷ Risk = {reward:,.0f} ÷ {risk:,.0f}",
                None, TEXT)
        row(10, "Kết quả:",
                f"1 : {rr:.2f}",
                None, GREEN if ok else RED, True)

        verdict = ("✅ Đạt chuẩn — R/R ≥ 1:2, có thể vào lệnh"
                   if ok else
                   "⚠️ Chưa đạt — R/R < 1:2, nên chờ điểm tốt hơn")
        tk.Label(outer, text=verdict,
                 font=("Segoe UI", 9, "italic"),
                 fg=GREEN if ok else GOLD,
                 bg=BG_CARD, pady=4
                 ).grid(row=11, column=0, columnspan=2, sticky="w", padx=4)

    def hide(self, event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None



# ── LEVEL TOOLTIP (Hỗ trợ / Kháng cự) ────────────────────
class LevelTooltip:
    def __init__(self, card_frame, label_widget, app, mode):
        """mode = 'sup' | 'res'"""
        self.app  = app; self.mode = mode; self.tip = None
        self._ref = card_frame
        for w in (card_frame, label_widget):
            w.bind("<Enter>", self.show, add="+")
            w.bind("<Leave>", self.hide, add="+")

    def show(self, event=None):
        if self.tip: return
        d = getattr(self.app, "_levels_data", {})
        if not d: return

        sup   = sorted(d.get("sup", []), reverse=True)  # giảm dần
        res   = sorted(d.get("res", []))                 # tăng dần
        close = d.get("close", 0)
        ht    = d.get("ht", 0)   # hỗ trợ gần nhất
        kc    = d.get("kc", 0)   # kháng cự gần nhất

        is_sup  = (self.mode == "sup")
        levels  = sup if is_sup else res
        nearest = ht  if is_sup else kc
        title   = "🔵  Các vùng Hỗ trợ" if is_sup else "🔴  Các vùng Kháng cự"
        col_hi  = "#3b82f6" if is_sup else RED

        x = self._ref.winfo_rootx()
        y = self._ref.winfo_rooty() + self._ref.winfo_height() + 6

        self.tip = tw = tk.Toplevel(self._ref)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.configure(bg=BORDER)

        outer = tk.Frame(tw, bg=BG_CARD, padx=12, pady=8)
        outer.pack(padx=1, pady=1)

        # Title
        tk.Label(outer, text=title,
                 font=("Segoe UI", 10, "bold"), fg=ACCENT, bg=BG_CARD,
                 pady=4).grid(row=0, column=0, columnspan=3, sticky="w")

        # Giá hiện tại
        tk.Label(outer,
                 text=f"📊 Giá hiện tại: {close:,.0f} VNĐ",
                 font=("Segoe UI", 9, "italic"), fg=TEXT_DIM, bg=BG_CARD,
                 pady=2).grid(row=1, column=0, columnspan=3, sticky="w")

        ttk.Separator(outer, orient="horizontal"
                      ).grid(row=2, column=0, columnspan=3, sticky="ew", pady=4)

        # Header
        hdr = dict(font=("Segoe UI", 8, "bold"), fg=TEXT_DIM,
                   bg=BG_ENTRY, padx=10, pady=3)
        tk.Label(outer, text="Giá",          **hdr).grid(row=3, column=0, sticky="ew", padx=(0,1))
        tk.Label(outer, text="Khoảng cách",  **hdr).grid(row=3, column=1, sticky="ew", padx=(0,1))
        tk.Label(outer, text="",              **hdr).grid(row=3, column=2, sticky="ew")

        for r, lv in enumerate(levels, 4):
            active = (abs(lv - nearest) < 1)  # là mức gần nhất
            bg = "#1c2733" if active else BG_CARD
            fg = col_hi if active else TEXT_DIM
            pct = (lv - close) / close * 100 if close else 0
            pct_str = f"{pct:+.1f}%"
            note    = "← Gần nhất" if active else ""
            tk.Label(outer, text=f"{lv:,.0f}",
                     font=("Consolas", 9), fg=fg, bg=bg,
                     padx=10, pady=3, anchor="e"
                     ).grid(row=r, column=0, sticky="ew", padx=(0,1), pady=1)
            tk.Label(outer, text=pct_str,
                     font=("Consolas", 9), fg=GREEN if pct >= 0 else RED, bg=bg,
                     padx=10, pady=3, anchor="center"
                     ).grid(row=r, column=1, sticky="ew", padx=(0,1), pady=1)
            tk.Label(outer, text=note,
                     font=("Segoe UI", 9, "italic"), fg=col_hi, bg=bg,
                     padx=10, pady=3, anchor="w"
                     ).grid(row=r, column=2, sticky="ew", pady=1)

    def hide(self, event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


# ── INFO TOOLTIP (Mentor Explanations) ─────────────────────
class InfoTooltip:
    def __init__(self, widget, title, text, fg=ACCENT):
        self.widget = widget; self.title = title; self.text = text; self.fg = fg
        self.tip = None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, event=None):
        if self.tip: return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.configure(bg=BORDER)
        outer = tk.Frame(tw, bg=BG_CARD, padx=14, pady=10)
        outer.pack(padx=1, pady=1)
        tk.Label(outer, text=self.title, font=("Segoe UI", 10, "bold"), fg=self.fg, bg=BG_CARD).pack(anchor="w")
        ttk.Separator(outer, orient="horizontal").pack(fill="x", pady=4)
        tk.Label(outer, text=self.text, font=("Segoe UI", 9), fg=TEXT, bg=BG_CARD, justify="left", wraplength=400).pack(anchor="w")

    def hide(self, event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None

# ── SIGNAL TOOLTIP ───────────────────────────────────────────
class SignalTooltip:
    SIGNALS = {
        "MUA THĂM DÒ": {
            "icon": "🟢",
            "color": None,   # dùng GREEN
            "title": "MUA THĂM DÒ — Cơ hội vào lệnh",
            "conditions": [
                ("📍", "Giá đang trong vùng Hỗ trợ (≤ +3% so với HT)"),
                ("🕯", "Xuất hiện nến Hammer / Pin Bar đảo chiều"),
            ],
            "action": "Có thể mua thăm dò 20–30% vị thế. Đặt cắt lỗ −5% dưới vùng HT.",
            "risk": "Thấp → Trung bình",
        },
        "KHÔNG MUA": {
            "icon": "🔴",
            "color": None,   # dùng RED
            "title": "KHÔNG MUA — Tín hiệu bán tháo",
            "conditions": [
                ("📍", "Giá chạm Hỗ trợ nhưng đóng cửa thấp hơn mở cửa"),
                ("💥", "Khối lượng tăng đột biến (≥ 1.5× TB20) — lực bán mạnh"),
            ],
            "action": "Không vào lệnh. Nếu đang giữ, xem xét cắt lỗ hoặc chờ xác nhận tiếp.",
            "risk": "Cao — phân kỳ giá & volume",
        },
        "THEO DÕI": {
            "icon": "🟡",
            "color": None,   # dùng GOLD
            "title": "THEO DÕI — Chờ xác nhận thêm",
            "conditions": [
                ("📍", "Giá trong vùng Hỗ trợ nhưng chưa có tín hiệu nến đảo chiều rõ"),
                ("🔎", "Volume chưa đủ cao để xác nhận lực cầu"),
            ],
            "action": "Đưa vào watchlist. Chờ thêm 1–2 phiên để xác nhận hướng giá.",
            "risk": "Trung bình — chưa rõ xu hướng",
        },
        "BREAKOUT": {
            "icon": "🚀",
            "color": None,   # dùng GREEN
            "title": "BREAKOUT — Giá vượt Kháng cự",
            "conditions": [
                ("🎯", "Giá đang tại hoặc vượt vùng Kháng cự (≤ +3%)"),
                ("💥", "Khối lượng đột biến ≥ 1.5× TB20 — xác nhận breakout thật"),
            ],
            "action": "Có thể mua momentum 20–30%. Mục tiêu: KC tiếp theo. SL: dưới đường KC vừa phá.",
            "risk": "Trung bình — cần theo dõi retest",
        },
        "BULL TRAP?": {
            "icon": "⚠️",
            "color": None,   # dùng ORANGE
            "title": "BULL TRAP? — Cảnh báo bẫy tăng",
            "conditions": [
                ("🎯", "Giá áp sát vùng Kháng cự"),
                ("📉", "Volume không đột biến — thiếu lực cầu đẩy phá vùng"),
            ],
            "action": "Không mua đuổi. Chờ giá phá KC có volume xác nhận hoặc quay lại HT.",
            "risk": "Cao — nguy cơ giá quay đầu",
        },
        "QUAN SÁT": {
            "icon": "⏸",
            "color": None,   # dùng TEXT_DIM
            "title": "QUAN SÁT — Giá trong vùng trung lập",
            "conditions": [
                ("📊", "Giá không gần HT cũng không gần KC"),
                ("🔎", "Không có tín hiệu đặc biệt về volume hoặc nến"),
            ],
            "action": "Không hành động. Chờ giá về vùng HT hoặc tiếp cận KC rồi mới đánh giá.",
            "risk": "N/A — nằm ngoài vùng giao dịch",
        },
    }

    def __init__(self, card_frame, label_widget, app):
        self.app = app; self.tip = None
        self._ref = card_frame
        for w in (card_frame, label_widget):
            w.bind("<Enter>", self.show, add="+")
            w.bind("<Leave>", self.hide, add="+")

    def show(self, event=None):
        if self.tip: return
        raw_sig = getattr(self.app, "_sig_key", "")
        # Tìm key khớp (bỏ emoji, trim)
        info = None
        for k, v in self.SIGNALS.items():
            if k in raw_sig:
                info = v; break
        if info is None: return

        x = self._ref.winfo_rootx()
        y = self._ref.winfo_rooty() + self._ref.winfo_height() + 6

        self.tip = tw = tk.Toplevel(self._ref)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.configure(bg=BORDER)

        outer = tk.Frame(tw, bg=BG_CARD, padx=14, pady=10)
        outer.pack(padx=1, pady=1)

        # Xác định màu theo tín hiệu
        sig_color_map = {
            "MUA THĂM DÒ": GREEN,
            "KHÔNG MUA":   RED,
            "THEO DÕI":    GOLD,
            "BREAKOUT":    GREEN,
            "BULL TRAP?":  ORANGE,
            "QUAN SÁT":    TEXT_DIM,
        }
        col = sig_color_map.get(next((k for k in self.SIGNALS if k in raw_sig), ""), ACCENT)

        # Title
        tk.Label(outer,
                 text=f"{info['icon']}  {info['title']}",
                 font=("Segoe UI", 10, "bold"), fg=col, bg=BG_CARD,
                 pady=4).grid(row=0, column=0, columnspan=2, sticky="w")

        ttk.Separator(outer, orient="horizontal"
                      ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=4)

        # Điều kiện
        tk.Label(outer, text="Điều kiện kích hoạt:",
                 font=("Segoe UI", 8, "bold"), fg=TEXT_DIM, bg=BG_CARD,
                 anchor="w").grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 2))

        for r, (icon, cond) in enumerate(info["conditions"], 3):
            tk.Label(outer, text=f"{icon}  {cond}",
                     font=("Segoe UI", 9), fg=TEXT, bg=BG_CARD,
                     anchor="w", padx=4, pady=1
                     ).grid(row=r, column=0, columnspan=2, sticky="w")

        base_row = 3 + len(info["conditions"])

        ttk.Separator(outer, orient="horizontal"
                      ).grid(row=base_row, column=0, columnspan=2, sticky="ew", pady=6)

        # Gợi ý hành động
        tk.Label(outer, text="💡 Gợi ý:",
                 font=("Segoe UI", 8, "bold"), fg=TEXT_DIM, bg=BG_CARD,
                 anchor="w").grid(row=base_row+1, column=0, columnspan=2, sticky="w")
        tk.Label(outer, text=info["action"],
                 font=("Segoe UI", 9, "italic"), fg=col, bg=BG_CARD,
                 anchor="w", padx=4, pady=2, wraplength=340
                 ).grid(row=base_row+2, column=0, columnspan=2, sticky="w")

        ttk.Separator(outer, orient="horizontal"
                      ).grid(row=base_row+3, column=0, columnspan=2, sticky="ew", pady=4)

        # Rủi ro
        tk.Label(outer, text="⚖️ Mức rủi ro:",
                 font=("Segoe UI", 8, "bold"), fg=TEXT_DIM, bg=BG_CARD,
                 anchor="w").grid(row=base_row+4, column=0, sticky="w")
        tk.Label(outer, text=info["risk"],
                 font=("Segoe UI", 9, "bold"), fg=col, bg=BG_CARD,
                 anchor="w", padx=4
                 ).grid(row=base_row+4, column=1, sticky="w")

    def hide(self, event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


# ── EXIT SIGNAL ANALYZER ─────────────────────────────────────
class ExitAnalyzer:
    """
    Phân tích tín hiệu Cắt Lỗ / Chốt Lời / Giữ Nguyên dựa trên:
    - Mô hình nến Nhật (Doji, Hammer, Shooting Star, Engulfing, Harami...)
    - RSI (quá mua / quá bán)
    - MACD (crossover, divergence)
    - Bollinger Bands (giá chạm dải)
    - Vị trí so với HT / KC
    """

    # ── Candlestick pattern detection ──────────────────────────
    @staticmethod
    def _body(row):   return abs(row['Close'] - row['Open'])
    @staticmethod
    def _range_(row): return row['High'] - row['Low'] if row['High'] != row['Low'] else 1e-9
    @staticmethod
    def _upper(row):  return row['High'] - max(row['Open'], row['Close'])
    @staticmethod
    def _lower(row):  return min(row['Open'], row['Close']) - row['Low']

    @classmethod
    def detect_candle_patterns(cls, hist):
        """
        Nhận diện các mô hình nến trong 3 phiên cuối.
        Trả về list[(pattern_name, signal, strength)]
        signal: 'sell' | 'buy' | 'neutral'
        strength: 1..3
        """
        signals = []
        n = len(hist)
        if n < 1:
            return signals

        c0 = hist.iloc[-1]   # phiên hiện tại
        c1 = hist.iloc[-2] if n >= 2 else None
        c2 = hist.iloc[-3] if n >= 3 else None

        body0   = cls._body(c0)
        range0  = cls._range_(c0)
        upper0  = cls._upper(c0)
        lower0  = cls._lower(c0)
        is_bull0 = c0['Close'] >= c0['Open']
        is_bear0 = c0['Close'] <  c0['Open']
        body_pct = body0 / range0 if range0 else 0

        # ── 1. Doji (thân rất nhỏ) ──────────────────────────
        if body_pct < 0.1:
            signals.append(("Doji", "neutral", 1))

        # ── 2. Hammer (nến búa đáy) — tín hiệu đảo chiều tăng
        if lower0 > 2 * body0 and upper0 < body0 and body0 > 0:
            signals.append(("Hammer 🔨", "buy", 2))

        # ── 3. Shooting Star (nến sao rơi) — đảo chiều giảm
        if upper0 > 2 * body0 and lower0 < body0 and body0 > 0:
            signals.append(("Shooting Star 💫", "sell", 2))

        # ── 4. Marubozu tăng mạnh (thân >80% range, nến xanh)
        if is_bull0 and body_pct > 0.8:
            signals.append(("Marubozu Tăng 🟢", "buy", 2))

        # ── 5. Marubozu giảm mạnh (thân >80% range, nến đỏ)
        if is_bear0 and body_pct > 0.8:
            signals.append(("Marubozu Giảm 🔴", "sell", 2))

        if c1 is not None:
            body1  = cls._body(c1)
            is_bull1 = c1['Close'] >= c1['Open']
            is_bear1 = c1['Close'] <  c1['Open']

            # ── 6. Bullish Engulfing (nuốt tăng)
            if (is_bear1 and is_bull0
                    and c0['Open'] <= c1['Close']
                    and c0['Close'] >= c1['Open']):
                signals.append(("Bullish Engulfing 🔥", "buy", 3))

            # ── 7. Bearish Engulfing (nuốt giảm)
            if (is_bull1 and is_bear0
                    and c0['Open'] >= c1['Close']
                    and c0['Close'] <= c1['Open']):
                signals.append(("Bearish Engulfing ☠️", "sell", 3))

            # ── 8. Bullish Harami
            if (is_bear1 and is_bull0
                    and c0['Open'] > c1['Close']
                    and c0['Close'] < c1['Open']
                    and body0 < body1):
                signals.append(("Bullish Harami 🌱", "buy", 2))

            # ── 9. Bearish Harami
            if (is_bull1 and is_bear0
                    and c0['Open'] < c1['Close']
                    and c0['Close'] > c1['Open']
                    and body0 < body1):
                signals.append(("Bearish Harami 🌧️", "sell", 2))

        if c1 is not None and c2 is not None:
            is_bear2 = c2['Close'] < c2['Open']
            is_bull2 = c2['Close'] >= c2['Open']

            # ── 10. Morning Star (sao mai — đảo chiều tăng)
            if (is_bear2
                    and cls._body(c1) < 0.3 * cls._body(c2)
                    and is_bull0
                    and c0['Close'] > (c2['Open'] + c2['Close']) / 2):
                signals.append(("Morning Star ⭐", "buy", 3))

            # ── 11. Evening Star (sao hôm — đảo chiều giảm)
            if (is_bull2
                    and cls._body(c1) < 0.3 * cls._body(c2)
                    and is_bear0
                    and c0['Close'] < (c2['Open'] + c2['Close']) / 2):
                signals.append(("Evening Star 🌙", "sell", 3))

            # ── 12. Three Black Crows (3 quạ đen — giảm mạnh)
            if (is_bear0 and is_bear1 and is_bear2
                    and c0['Close'] < c1['Close'] < c2['Close']):
                signals.append(("Three Black Crows 🐦‍⬛", "sell", 3))

            # ── 13. Three White Soldiers (3 lính trắng — tăng mạnh)
            if (is_bull0 and is_bull1 and is_bull2
                    and c0['Close'] > c1['Close'] > c2['Close']):
                signals.append(("Three White Soldiers 🪖", "buy", 3))

        return signals

    # ── Technical Indicators ────────────────────────────────────
    @staticmethod
    def calc_rsi(hist, period=14):
        """Tính RSI — Relative Strength Index."""
        delta = hist['Close'].diff()
        gain  = delta.clip(lower=0).rolling(period).mean()
        loss  = (-delta.clip(upper=0)).rolling(period).mean()
        rs    = gain / loss.replace(0, 1e-9)
        return (100 - 100 / (1 + rs)).iloc[-1]

    @staticmethod
    def calc_macd(hist, fast=12, slow=26, signal=9):
        """
        Tính MACD và Signal line.
        Trả về (macd_val, signal_val, hist_val, prev_hist)
        """
        close = hist['Close']
        ema_fast = close.ewm(span=fast, adjust=False).mean()
        ema_slow = close.ewm(span=slow, adjust=False).mean()
        macd     = ema_fast - ema_slow
        sig      = macd.ewm(span=signal, adjust=False).mean()
        histogram = macd - sig
        return (
            macd.iloc[-1],
            sig.iloc[-1],
            histogram.iloc[-1],
            histogram.iloc[-2] if len(histogram) >= 2 else 0,
        )

    @staticmethod
    def calc_bb(hist, period=20, std=2):
        """
        Tính Bollinger Bands.
        Trả về (upper, middle, lower, %B)
        """
        close  = hist['Close']
        mid    = close.rolling(period).mean()
        sd     = close.rolling(period).std()
        upper  = mid + std * sd
        lower  = mid - std * sd
        last_c = close.iloc[-1]
        pct_b  = (last_c - lower.iloc[-1]) / (upper.iloc[-1] - lower.iloc[-1] + 1e-9)
        return upper.iloc[-1], mid.iloc[-1], lower.iloc[-1], pct_b

    # ── Main analysis ───────────────────────────────────────────
    @classmethod
    def analyze(cls, hist, entry_price, ht, kc):
        """
        Phân tích tổng hợp → trả về dict với:
          verdict  : 'CẮT LỖ' | 'CHỐT LỜI' | 'GIỮ NGUYÊN'
          score    : int (điểm sell_pressure – buy_pressure)
          rsi      : float
          macd_h   : float
          pct_b    : float
          signals  : list[(name, side, strength)]
          sl_price : float — mức cắt lỗ gợi ý
          tp1      : float — mức chốt lời 50%
          tp2      : float — mức chốt lời 100%
          reasons  : list[str]
        """
        close    = hist['Close'].iloc[-1]
        patterns = cls.detect_candle_patterns(hist)

        # ── Điểm kỹ thuật ──────────────────────────────────────
        buy_score  = 0
        sell_score = 0
        reasons    = []

        # 1. Nến Nhật
        for name, side, strength in patterns:
            if side == 'buy':
                buy_score  += strength
                reasons.append((f"🕯 Nến {name} — tín hiệu tăng", 'buy'))
            elif side == 'sell':
                sell_score += strength
                reasons.append((f"🕯 Nến {name} — tín hiệu giảm", 'sell'))
            # neutral: doji — không cộng điểm

        # 2. RSI
        try:
            rsi = cls.calc_rsi(hist)
        except Exception:
            rsi = 50.0
        if rsi >= 70:
            sell_score += 2
            reasons.append((f"📊 RSI = {rsi:.1f} — vùng QUÁ MUA (≥70), rủi ro điều chỉnh", 'sell'))
        elif rsi <= 30:
            buy_score  += 2
            reasons.append((f"📊 RSI = {rsi:.1f} — vùng QUÁ BÁN (≤30), cơ hội phục hồi", 'buy'))
        elif rsi >= 60:
            sell_score += 1
            reasons.append((f"📊 RSI = {rsi:.1f} — đang nghiêng về vùng mua mạnh", 'sell'))
        elif rsi <= 40:
            buy_score  += 1
            reasons.append((f"📊 RSI = {rsi:.1f} — đang nghiêng về vùng bán mạnh", 'buy'))
        else:
            reasons.append((f"📊 RSI = {rsi:.1f} — vùng trung lập (40–60)", 'neutral'))

        # 3. MACD
        try:
            macd_v, sig_v, macd_h, prev_h = cls.calc_macd(hist)
        except Exception:
            macd_v = sig_v = macd_h = prev_h = 0
        if macd_h > 0 and prev_h <= 0:
            buy_score  += 2
            reasons.append(("📈 MACD cắt lên Signal (Golden Cross) — momentum tăng", 'buy'))
        elif macd_h < 0 and prev_h >= 0:
            sell_score += 2
            reasons.append(("📉 MACD cắt xuống Signal (Death Cross) — momentum giảm", 'sell'))
        elif macd_h > 0 and macd_h > prev_h:
            buy_score  += 1
            reasons.append((f"📈 MACD Histogram đang tăng ({macd_h:.2f}) — lực mua tăng", 'buy'))
        elif macd_h < 0 and macd_h < prev_h:
            sell_score += 1
            reasons.append((f"📉 MACD Histogram đang giảm ({macd_h:.2f}) — lực bán tăng", 'sell'))
        else:
            reasons.append((f"📊 MACD Histogram = {macd_h:.2f} — chưa có tín hiệu rõ", 'neutral'))

        # 4. Bollinger Bands
        try:
            bb_up, bb_mid, bb_lo, pct_b = cls.calc_bb(hist)
        except Exception:
            bb_up = bb_mid = bb_lo = close; pct_b = 0.5
        if pct_b >= 1.0:
            sell_score += 2
            reasons.append((f"🎯 Giá chạm dải TRÊN Bollinger (%B={pct_b:.2f}) — áp lực chốt lời", 'sell'))
        elif pct_b <= 0.0:
            buy_score  += 2
            reasons.append((f"🎯 Giá chạm dải DƯỚI Bollinger (%B={pct_b:.2f}) — vùng quá bán", 'buy'))
        elif pct_b >= 0.8:
            sell_score += 1
            reasons.append((f"🎯 %B Bollinger = {pct_b:.2f} — gần dải trên", 'sell'))
        elif pct_b <= 0.2:
            buy_score  += 1
            reasons.append((f"🎯 %B Bollinger = {pct_b:.2f} — gần dải dưới", 'buy'))

        # 5. Vị trí vs HT / KC
        if ht and close < ht * 0.93:
            sell_score += 3
            reasons.append((f"🛑 Giá ({close:,.0f}) đã PHÁ VỠ hỗ trợ {ht:,.0f} > 7% — tín hiệu CẮT LỖ", 'sell'))
        elif kc and close >= kc * 0.97:
            sell_score += 2
            reasons.append((f"🎯 Giá ({close:,.0f}) đang áp sát kháng cự {kc:,.0f} — vùng chốt lời", 'sell'))
        elif ht and close <= ht * 1.03:
            buy_score  += 1
            reasons.append((f"📌 Giá đang trong vùng hỗ trợ {ht:,.0f} — tín hiệu giữ/mua thêm", 'buy'))

        # 6. Lãi/lỗ so với entry (nếu có)
        pnl_pct = None
        if entry_price and entry_price > 0:
            pnl_pct = (close - entry_price) / entry_price * 100
            if pnl_pct <= -7:
                sell_score += 4
                reasons.append((f"✂️ Lỗ {pnl_pct:.1f}% từ giá vào ({entry_price:,.0f}) — đã chạm ngưỡng CẮT LỖ 7%", 'sell'))
            elif pnl_pct >= 20:
                sell_score += 3
                reasons.append((f"💰 Lãi {pnl_pct:.1f}% từ giá vào ({entry_price:,.0f}) — vùng CHỐT LỜI tốt (≥20%)", 'sell'))
            elif pnl_pct >= 12:
                sell_score += 1
                reasons.append((f"💰 Lãi {pnl_pct:.1f}% — có thể chốt 50% lợi nhuận", 'sell'))

        # ── Net score & verdict ─────────────────────────────────
        net = sell_score - buy_score
        is_loss = pnl_pct is not None and pnl_pct < 0

        if net >= 4:
            verdict = 'BÁN CẮT LỖ' if is_loss else 'CHỐT LỜI'
        elif net >= 2:
            verdict = 'HẠ TỶ TRỌNG' if is_loss else 'CHỐT LỜI 1 PHẦN'
        elif net <= -3:
            verdict = 'MUA THÊM'
        else:
            verdict = 'GIỮ NGUYÊN'

        # Rõ ràng là cắt lỗ (> 7% loss hoặc phá HT)
        if entry_price and entry_price > 0 and pnl_pct is not None and pnl_pct <= -7:
            verdict = 'CẮT LỖ'
        elif ht and close < ht * 0.93:
            verdict = 'CẮT LỖ'
        elif kc and close >= kc * 0.98 and net >= 2:
            verdict = 'BÁN KỸ THUẬT' if is_loss else 'CHỐT LỜI'
        elif entry_price and entry_price > 0 and pnl_pct is not None and pnl_pct >= 15 and net >= 1:
            verdict = 'CHỐT LỜI'

        # ── Mức giá gợi ý ──────────────────────────────────────
        sl_price = ht * 0.95 if ht else close * 0.93
        if entry_price and entry_price > 0:
            sl_price = max(sl_price, entry_price * 0.93)
            
        if entry_price and entry_price > 0 and entry_price >= (kc * 0.98 if kc else 0):
            # Nếu lỡ đu đỉnh, dùng target cơ bản
            tp1 = entry_price * 1.05
            tp2 = entry_price * 1.10
        else:
            tp1 = (close + kc) / 2 if kc else close * 1.08
            tp2 = kc * 0.98 if kc else close * 1.15
            
        # Sửa logic TP bị thấp hơn giá hiện tại
        if tp1 <= close: tp1 = close * 1.05
        if tp2 <= close: tp2 = close * 1.08

        return dict(
            verdict   = verdict,
            net_score = net,
            buy_score = buy_score,
            sell_score= sell_score,
            rsi       = rsi,
            macd_h    = macd_h,
            pct_b     = pct_b,
            bb_up     = bb_up,
            bb_lo     = bb_lo,
            patterns  = patterns,
            sl_price  = sl_price,
            tp1       = tp1,
            tp2       = tp2,
            close     = close,
            pnl_pct   = pnl_pct,
            reasons   = reasons,
        )


# ── PORTFOLIO MANAGER ────────────────────────────────────────
class PortfolioManager:
    """Load/save danh mục cổ phiếu cá nhân từ file JSON."""
    def __init__(self, filepath=PORTFOLIO_FILE):
        self.filepath = filepath
        self._data: list = []
        self.load()

    def load(self):
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            self._data = []

    def save(self):
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    def add(self, ticker, entry_date, entry_price, quantity, note=""):
        self._data.append({
            "ticker":      ticker.upper().strip(),
            "entry_date":  entry_date,
            "entry_price": float(entry_price),
            "quantity":    int(quantity) if str(quantity).strip() else 0,
            "note":        note,
        })
        self.save()

    def remove(self, index):
        if 0 <= index < len(self._data):
            self._data.pop(index)
            self.save()

    def for_ticker(self, ticker):
        """Trả về list (index, position) của mã cổ phiếu đã cho."""
        t = ticker.upper().strip()
        return [(i, p) for i, p in enumerate(self._data) if p["ticker"] == t]

    @property
    def all(self):
        return self._data


class QW(io.TextIOBase):
    def write(self, m):
        if m.strip(): log_q.put(m)
        return len(m)
    def flush(self): pass

# ── WORKER THREAD ─────────────────────────────────────────────
def run_analysis(ticker, date_from, date_to, n_days, cb):
    import yfinance as yf
    old = sys.stdout; sys.stdout = QW()
    try:
        raw = ticker.upper().strip()
        if not raw:
            log_q.put("[!] Chưa nhập mã!"); cb(None); return
        try:
            dt_from = datetime.strptime(date_from, "%d/%m/%Y")
            dt_to   = datetime.strptime(date_to,   "%d/%m/%Y")
            if dt_from >= dt_to:
                log_q.put("[!] Ngày bắt đầu phải trước ngày kết thúc!"); cb(None); return
        except ValueError:
            log_q.put("[!] Định dạng ngày sai — dùng DD/MM/YYYY"); cb(None); return

        ticker_sym = f"{raw}.VN" if not raw.endswith(".VN") else raw
        log_q.put(f"▶  Lấy dữ liệu {raw}  [{date_from} → {date_to}] ...")
        hist = yf.Ticker(ticker_sym).history(
            start=dt_from.strftime("%Y-%m-%d"),
            end  =(dt_to + timedelta(days=1)).strftime("%Y-%m-%d"),
        )
        if hist.empty:
            log_q.put(f"[!] Không có dữ liệu cho '{raw}' trong khoảng này!"); cb(None); return

        close    = hist['Close'].iloc[-1]
        log_q.put(f"💰 Giá đóng cửa: {close:,.0f} VNĐ  |  📅 {len(hist)} phiên")

        if not HAS_MPF:
            log_q.put("[!] Thiếu mplfinance: pip install mplfinance"); cb(None); return

        log_q.put("🔍 Phân tích hỗ trợ / kháng cự ...")
        sup, res, min_a, max_a = analyze_support_resistance(hist)
        ht       = max([s for s in sup if s <= close], default=min_a)
        kc       = min([r for r in res if r >= close], default=max_a)
        hm       = hist.apply(is_hammer, axis=1)
        avg_vol  = hist['Volume'].rolling(20).mean().iloc[-1]
        last_vol = hist['Volume'].iloc[-1]
        rr_risk  = ht - ht * 0.95
        rr       = (kc * 0.98 - ht) / rr_risk if rr_risk > 0 else 0
        msg      = generate_trading_plan(raw, hist, ht, kc, hm)

        at_sup    = (close - ht) / ht <= 0.03
        at_res    = close >= kc and (close - kc) / kc <= 0.03
        vol_surge = last_vol >= 1.5 * avg_vol
        hammer    = hm.notna().iloc[-1]

        if   at_sup and hammer:                                         sig, sc = "🟢 MUA THĂM DÒ",  GREEN
        elif at_sup and vol_surge and close < hist['Open'].iloc[-1]:    sig, sc = "🔴 KHÔNG MUA",     RED
        elif at_sup:                                                    sig, sc = "🟡 THEO DÕI",      GOLD
        elif at_res and vol_surge:                                      sig, sc = "🚀 BREAKOUT",      GREEN
        elif at_res:                                                    sig, sc = "⚠️ BULL TRAP?",   ORANGE
        else:                                                           sig, sc = "⏸ QUAN SÁT",      TEXT_DIM

        chart_q.put(dict(raw=raw, hist=hist, sup=sup, res=res, hm=hm,
                         close=close, ht=ht, kc=kc, rr=rr, msg=msg,
                         vol_surge=vol_surge, last_vol=last_vol, avg_vol=avg_vol,
                         signal=sig, sig_color=sc, n_days=n_days))
        log_q.put("✅ Phân tích xong — đang vẽ biểu đồ ...")
        cb("ok")
    except SystemExit:
        log_q.put("[!] Dừng — mã không hợp lệ."); cb(None)
    except Exception as e:
        log_q.put(f"[LỖI] {e}"); cb(None)
    finally:
        sys.stdout = old


# ── APP ───────────────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("🏹 Thợ Săn Điểm Vào")
        self.geometry("1280x800")
        self.minsize(900, 600)
        self.configure(bg=BG)
        self._fig = self._cw = self._tb = None
        self._after_ids = []
        self._dark_mode  = True          # bắt đầu ở dark mode
        self._vol_ratio  = 0.0   # tỷ lệ Volume/MA20 phiên cuối
        self._cur_ticker = "—"   # mã đang phân tích
        self._rr_data    = {}    # dữ liệu để RR tooltip
        self._levels_data = {}   # dữ liệu để Level tooltip
        self._sig_key    = ""    # tín hiệu hiện tại để Signal tooltip
        self._portfolio  = PortfolioManager()   # danh mục cá nhân
        self._port_prices = {}   # {ticker: (close, ht, kc)} — cập nhật sau mỗi lần phân tích
        self._port_hist = {}     # Dữ liệu nến lịch sử cho từng mã
        # Bot Telegram thread
        self._bot_stop   = threading.Event()
        self._bot_thread = None
        self._build_scroll_shell()   # bộ khung scroll toàn trang
        self._build_content()        # nội dung vào scroll_frame
        self._after_ids.append(self.after(100,  self._poll_log))
        self._after_ids.append(self.after(200,  self._poll_chart))
        self._start_bot_thread()     # khởi động Telegram bot ngầm
        self._start_portfolio_sync() # đồng bộ giá cho portfolio

    # ── SCROLL SHELL ──────────────────────────────────────────
    def _build_scroll_shell(self):
        """Tạo Canvas + Scrollbar bao phủ toàn cửa sổ."""
        self._master_canvas = tk.Canvas(self, bg=BG, bd=0,
                                        highlightthickness=0)
        vbar = ttk.Scrollbar(self, orient="vertical",
                             command=self._master_canvas.yview)
        self._master_canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self._master_canvas.pack(side="left", fill="both", expand=True)

        # Frame nội dung bên trong canvas
        self.sf = tk.Frame(self._master_canvas, bg=BG)
        self._win_id = self._master_canvas.create_window(
            (0, 0), window=self.sf, anchor="nw")

        # Kéo rộng sf theo chiều ngang canvas
        def _sync_width(e):
            self._master_canvas.itemconfig(self._win_id, width=e.width)
        self._master_canvas.bind("<Configure>", _sync_width)

        # Cập nhật scrollregion khi sf thay đổi chiều cao
        def _sync_scroll(e):
            self._master_canvas.configure(
                scrollregion=self._master_canvas.bbox("all"))
        self.sf.bind("<Configure>", _sync_scroll)

        # Cuộn chuột toàn trang
        def _wheel(e):
            self._master_canvas.yview_scroll(int(-1*(e.delta/120)), "units")
        self._master_canvas.bind_all("<MouseWheel>", _wheel)

    # ── CONTENT ───────────────────────────────────────────────
    def _build_content(self):
        S = self.sf   # tất cả widget pack vào đây

        # HEADER
        h = tk.Frame(S, bg=BG)
        h.pack(fill="x", padx=20, pady=(14, 4))
        tk.Label(h, text="🏹 THỢ SĂN ĐIỂM VÀO",
                 font=("Segoe UI", 20, "bold"), fg=ACCENT, bg=BG).pack(side="left")
        tk.Label(h, text="   Stock Technical Analyzer · Embedded Chart",
                 font=("Segoe UI", 10), fg=TEXT_DIM, bg=BG).pack(side="left", pady=(5, 0))
        # Badge trạng thái bot
        bot_txt = "🤖 Bot: ON" if BOT_AVAILABLE else "🤖 Bot: OFF"
        bot_fg  = GREEN if BOT_AVAILABLE else RED
        self._bot_lbl = tk.Label(
            h, text=bot_txt,
            font=("Segoe UI", 8), fg=bot_fg, bg=BG_ENTRY,
            padx=8, pady=4, relief="flat", bd=0)
        self._bot_lbl.pack(side="right", pady=(4, 0), padx=(4, 0))
        # Nút bật/tắt dark/light mode
        self._theme_btn = tk.Button(
            h, text="☀️ Sáng",
            font=("Segoe UI", 9), bg=BG_ENTRY, fg=TEXT_DIM,
            activebackground=BORDER, relief="flat", bd=0,
            cursor="hand2", padx=10, pady=4,
            command=self._toggle_theme)
        self._theme_btn.pack(side="right", pady=(4, 0))
        ttk.Separator(S).pack(fill="x", padx=20, pady=4)

        self._sty = sty = ttk.Style(self); sty.theme_use("clam")

        # ── DANH MỤC CÁ NHÂN ─────────────────────────────────
        pf_hdr = tk.Frame(S, bg=BG)
        pf_hdr.pack(fill="x", padx=20, pady=(8, 0))
        tk.Label(pf_hdr, text="📁 DANH MỤC CỦA TÔI",
                 font=("Segoe UI", 9, "bold"), fg=ENTRY_COLOR, bg=BG, anchor="w"
                 ).pack(side="left")
        tk.Button(pf_hdr, text="🗑 Xóa mục đã chọn",
                  font=("Segoe UI", 8), bg=BG_ENTRY, fg=RED,
                  activebackground=BORDER, relief="flat", bd=0,
                  cursor="hand2", padx=8, pady=3,
                  command=self._pf_remove_selected).pack(side="right")

        # Form nhập vị thế
        pf_form = tk.Frame(S, bg=BG_CARD)
        pf_form.pack(fill="x", padx=20, pady=(4, 0))
        fi = tk.Frame(pf_form, bg=BG_CARD)
        fi.pack(padx=12, pady=8, fill="x")

        def _lf(text, col, w=None):
            tk.Label(fi, text=text, font=("Segoe UI", 8), fg=TEXT_DIM,
                     bg=BG_CARD).grid(row=0, column=col, sticky="w",
                                       padx=(0, 4), pady=(0, 2))
        def _ef(var, col, width=10):
            e = tk.Entry(fi, textvariable=var, font=("Consolas", 10),
                         bg=BG_ENTRY, fg=TEXT, insertbackground=ACCENT,
                         relief="flat", bd=0, width=width, justify="center")
            e.grid(row=1, column=col, ipady=5, padx=(0, 8))
            return e

        self._pf_ticker  = tk.StringVar()
        self._pf_date    = tk.StringVar(value=datetime.now().strftime("%d/%m/%Y"))
        self._pf_price   = tk.StringVar()
        self._pf_qty     = tk.StringVar()
        self._pf_note    = tk.StringVar()

        _lf("Mã CP:",         0); _ef(self._pf_ticker, 0, 8)
        _lf("Ngày vào:",      1); _ef(self._pf_date,   1, 12)
        _lf("Giá vào (VNĐ):", 2); _ef(self._pf_price,  2, 12)
        _lf("Số CP:",         3); _ef(self._pf_qty,    3, 8)
        _lf("Ghi chú:",       4)
        tk.Entry(fi, textvariable=self._pf_note, font=("Segoe UI", 9),
                 bg=BG_ENTRY, fg=TEXT_DIM, insertbackground=ACCENT,
                 relief="flat", bd=0, width=18
                 ).grid(row=1, column=4, ipady=5, padx=(0, 10))
        tk.Button(fi, text="＋ Thêm",
                  font=("Segoe UI", 9, "bold"),
                  bg=ENTRY_COLOR, fg="#fff", activebackground="#7d52d0",
                  relief="flat", bd=0, cursor="hand2", padx=10, pady=4,
                  command=self._pf_add).grid(row=1, column=5)

        # Bảng danh mục — rowheight lớn hơn, font đẹp hơn
        pf_tf = tk.Frame(S, bg=BG_CARD, pady=2)
        pf_tf.pack(fill="x", padx=20, pady=(2, 6))
        pf_cols = ("Mã", "Ngày vào", "Giá vào", "Số CP",
                   "Giá hiện tại", "Lãi / Lỗ (%)", "Tiền Lãi/Lỗ", "Khuyến nghị", "Ghi chú")
        sty.configure("PF.Treeview",
                      background=BG_CARD, foreground=TEXT,
                      fieldbackground=BG_CARD,
                      rowheight=32, font=("Segoe UI", 10))
        sty.configure("PF.Treeview.Heading",
                      background=BG_ENTRY, foreground=ENTRY_COLOR,
                      font=("Segoe UI", 9, "bold"), relief="flat")
        sty.map("PF.Treeview",
                background=[("selected", ENTRY_COLOR + "44")],
                foreground=[("selected", TEXT)])
        self.pf_tree = ttk.Treeview(pf_tf, columns=pf_cols, show="headings",
                                    height=4, style="PF.Treeview")
        pf_cw = {"Mã": 75, "Ngày vào": 105, "Giá vào": 120, "Số CP": 80,
                 "Giá hiện tại": 120, "Lãi / Lỗ (%)": 100, "Tiền Lãi/Lỗ": 130, "Khuyến nghị": 200, "Ghi chú": 180}
        for c in pf_cols:
            self.pf_tree.heading(c, text=c)
            self.pf_tree.column(c, width=pf_cw[c], anchor="center")
        self.pf_tree.tag_configure("profit", foreground=GREEN)
        self.pf_tree.tag_configure("loss",   foreground=RED)
        self.pf_tree.tag_configure("hold",   foreground=GOLD)
        self.pf_tree.tag_configure("neutral",foreground=TEXT_DIM)
        _pf_vbar = ttk.Scrollbar(pf_tf, orient="vertical",
                                  command=self.pf_tree.yview)
        self.pf_tree.configure(yscrollcommand=_pf_vbar.set)
        _pf_vbar.pack(side="right", fill="y", padx=(0, 2), pady=4)
        self.pf_tree.pack(side="left", fill="x", expand=True, padx=(4, 0), pady=4)
        self._pf_refresh_table()
        self.pf_tree.bind("<<TreeviewSelect>>", self._on_pf_select)

        # INPUT BAR
        ib = tk.Frame(S, bg=BG_CARD)
        ib.pack(fill="x", padx=20, pady=(0, 4))
        ii = tk.Frame(ib, bg=BG_CARD)
        ii.pack(padx=16, pady=10, fill="x")

        # Row 0 — mã + nút
        tk.Label(ii, text="Mã cổ phiếu:", font=("Segoe UI", 11, "bold"),
                 fg=TEXT, bg=BG_CARD).grid(row=0, column=0, sticky="w", padx=(0, 10))

        self.tv = tk.StringVar()
        e = tk.Entry(ii, textvariable=self.tv, font=("Segoe UI", 14, "bold"),
                     bg=BG_ENTRY, fg=ACCENT, insertbackground=ACCENT,
                     relief="flat", bd=0, width=10, justify="center")
        e.grid(row=0, column=1, ipady=7, padx=(0, 12))
        e.bind("<Return>", lambda _: self._go())
        e.focus_set()

        tk.Label(ii, text="HPG · SSI · FPT · VNM · MWG",
                 font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG_CARD
                 ).grid(row=1, column=1, sticky="w", pady=(2, 0))

        self.btn = tk.Button(ii, text="  🔍  PHÂN TÍCH  ",
                             font=("Segoe UI", 11, "bold"),
                             bg=ACCENT, fg="#fff", activebackground="#1f6feb",
                             activeforeground="#fff", relief="flat", bd=0,
                             cursor="hand2", padx=10, pady=5, command=self._go)
        self.btn.grid(row=0, column=2, padx=(0, 8))

        tk.Button(ii, text="🔄 Reset", font=("Segoe UI", 9),
                  bg=BG_ENTRY, fg=TEXT_DIM, activebackground=BORDER,
                  relief="flat", bd=0, cursor="hand2", padx=8, pady=5,
                  command=self._reset).grid(row=0, column=3)

        # Row 2 — lọc ngày + số ngày bảng
        today   = datetime.now()
        six_ago = today - timedelta(days=182)

        def _lbl(t, c):
            tk.Label(ii, text=t, font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_CARD
                     ).grid(row=2, column=c, sticky="w", padx=(2, 4), pady=(8, 0))

        def _ent(var, c, w=11):
            en = tk.Entry(ii, textvariable=var, font=("Consolas", 10),
                          bg=BG_ENTRY, fg=TEXT, insertbackground=ACCENT,
                          relief="flat", bd=0, width=w, justify="center")
            en.grid(row=2, column=c, ipady=4, padx=(0, 8), pady=(8, 0))
            return en

        _lbl("Từ ngày:", 0)
        self.date_from = tk.StringVar(value=six_ago.strftime("%d/%m/%Y"))
        _ent(self.date_from, 1)

        _lbl("Đến ngày:", 2)
        self.date_to = tk.StringVar(value=today.strftime("%d/%m/%Y"))
        _ent(self.date_to, 3)

        _lbl("Số ngày bảng:", 4)
        self.n_days_v = tk.StringVar(value="10")
        tk.Spinbox(ii, textvariable=self.n_days_v, from_=1, to=500, width=5,
                   font=("Consolas", 10), bg=BG_ENTRY, fg=ACCENT,
                   buttonbackground=BG_ENTRY, insertbackground=ACCENT,
                   relief="flat", bd=0, justify="center"
                   ).grid(row=2, column=5, ipady=4, padx=(0, 8), pady=(8, 0))

        tk.Button(ii, text="📅 6 tháng", font=("Segoe UI", 8),
                  bg=BG_ENTRY, fg=TEXT_DIM, activebackground=BORDER,
                  relief="flat", bd=0, cursor="hand2", padx=6, pady=3,
                  command=self._set_6mo).grid(row=2, column=6, pady=(8, 0), padx=(0, 4))

        tk.Button(ii, text="📅 1 năm", font=("Segoe UI", 8),
                  bg=BG_ENTRY, fg=TEXT_DIM, activebackground=BORDER,
                  relief="flat", bd=0, cursor="hand2", padx=6, pady=3,
                  command=self._set_1yr).grid(row=2, column=7, pady=(8, 0))

        # STATUS + PROGRESS
        self.sv = tk.StringVar(value="⏸  Sẵn sàng. Nhập mã → Enter hoặc bấm Phân Tích.")
        tk.Label(S, textvariable=self.sv, font=("Segoe UI", 9),
                 fg=GOLD, bg=BG, anchor="w").pack(fill="x", padx=22, pady=(4, 2))

        sty.configure("P.Horizontal.TProgressbar",
                      troughcolor=BG_CARD, background=ACCENT, thickness=3)
        self.pb = ttk.Progressbar(S, mode="indeterminate",
                                  style="P.Horizontal.TProgressbar")
        self.pb.pack(fill="x", padx=20, pady=(0, 6))

        # STAT CARDS
        sf2 = tk.Frame(S, bg=BG)
        sf2.pack(fill="x", padx=20, pady=(0, 6))
        labels = ["Giá hiện tại", "Hỗ trợ gần nhất", "Kháng cự gần nhất",
                  "Risk / Reward", "Tín hiệu", "Volume so TB20"]
        self._sv = {}; self._sl = {}; self._vol_card = None
        for i, lbl in enumerate(labels):
            sf2.columnconfigure(i, weight=1)
            card = tk.Frame(sf2, bg=BG_CARD)
            card.grid(row=0, column=i, sticky="nsew", padx=4)
            tk.Label(card, text=lbl, font=("Segoe UI", 8),
                     fg=TEXT_DIM, bg=BG_CARD).pack(pady=(8, 2))
            vv = tk.StringVar(value="—")
            cl = tk.Label(card, textvariable=vv, font=("Segoe UI", 13, "bold"),
                          fg=TEXT_DIM, bg=BG_CARD)
            cl.pack(pady=(0, 8))
            self._sv[lbl] = vv; self._sl[lbl] = cl
            if lbl == "Volume so TB20":
                self._vol_card = card
            if lbl == "Risk / Reward":
                self._rr_card = card
            if lbl == "Hỗ trợ gần nhất":
                self._ht_card = card
            if lbl == "Kháng cự gần nhất":
                self._kc_card = card
            if lbl == "Tín hiệu":
                self._sig_card = card
        # Gắn các tooltip
        if self._vol_card:
            VolumeTooltip(self._vol_card, self._sl["Volume so TB20"], self)
        if getattr(self, "_rr_card", None):
            RRTooltip(self._rr_card, self._sl["Risk / Reward"], self)
        if getattr(self, "_ht_card", None):
            LevelTooltip(self._ht_card, self._sl["Hỗ trợ gần nhất"], self, "sup")
        if getattr(self, "_kc_card", None):
            LevelTooltip(self._kc_card, self._sl["Kháng cự gần nhất"], self, "res")
        if getattr(self, "_sig_card", None):
            SignalTooltip(self._sig_card, self._sl["Tín hiệu"], self)



        # TABLE
        tk.Label(S, text="📋 PHIÊN GIAO DỊCH GẦN NHẤT",
                 font=("Segoe UI", 9, "bold"), fg=TEXT_DIM, bg=BG, anchor="w"
                 ).pack(fill="x", padx=20, pady=(4, 0))

        tf = tk.Frame(S, bg=BG_CARD)
        tf.pack(fill="x", padx=20, pady=(2, 4))
        cols = ("Ngày", "Mở cửa", "Cao nhất", "Thấp nhất", "Đóng cửa", "Khối lượng", "Thay đổi")
        sty.configure("Dark.Treeview",
                      background=BG_CARD, foreground=TEXT, fieldbackground=BG_CARD,
                      rowheight=22, font=("Consolas", 9))
        sty.configure("Dark.Treeview.Heading",
                      background=BG_ENTRY, foreground=TEXT_DIM,
                      font=("Segoe UI", 9, "bold"), relief="flat")
        sty.map("Dark.Treeview",
                background=[("selected", ACCENT + "55")],
                foreground=[("selected", TEXT)])
        self.tree = ttk.Treeview(tf, columns=cols, show="headings",
                                 height=15, style="Dark.Treeview")
        cw = {"Ngày": 100, "Mở cửa": 100, "Cao nhất": 100,
              "Thấp nhất": 100, "Đóng cửa": 100, "Khối lượng": 130, "Thay đổi": 90}
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=cw[c], anchor="center")
        self.tree.tag_configure("up",   foreground=GREEN)
        self.tree.tag_configure("down", foreground=RED)
        self.tree.tag_configure("flat", foreground=TEXT_DIM)

        _tree_vbar = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=_tree_vbar.set)
        _tree_vbar.pack(side="right", fill="y", padx=(0, 2), pady=2)
        self.tree.pack(side="left", fill="x", expand=True, padx=(2, 0), pady=2)

        # LOG STRIP
        self._log_lines = []
        self.lv = tk.StringVar(value="")
        lf = tk.Frame(S, bg=BG_CARD)
        lf.pack(fill="x", padx=20, pady=(0, 4))
        tk.Label(lf, textvariable=self.lv, font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG_CARD, anchor="w",
                 wraplength=1300).pack(fill="x", padx=10, pady=3)

        # CHART AREA — không có scroll riêng, nằm thẳng trong scroll_frame
        ch = tk.Frame(S, bg=BG)
        ch.pack(fill="x", padx=20, pady=(2, 0))
        tk.Label(ch, text="📊 BIỂU ĐỒ NẾN NHẬT",
                 font=("Segoe UI", 9, "bold"), fg=TEXT_DIM, bg=BG, anchor="w").pack(side="left")
        tk.Label(ch, text="  (có thể tương tác: zoom, pan bằng toolbar)",
                 font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG).pack(side="left", pady=(2, 0))

        self.cf = tk.Frame(S, bg=BG)
        self.cf.pack(fill="x", padx=20, pady=(4, 8))

        self.ph = tk.Label(self.cf,
                           text="📈\n\nNhập mã và bấm PHÂN TÍCH\nđể hiển thị biểu đồ nến Nhật",
                           font=("Segoe UI", 13), fg=TEXT_DIM, bg=BG,
                           justify="center", height=14)
        self.ph.pack(fill="x")

        # ── PANEL CẮT LỖ / CHỐT LỜI (Đã di chuyển lên trên) ──────

    # ── EXIT PANEL ────────────────────────────────────────────
    def _build_exit_panel(self, S):
        """Panel Cắt Lỗ / Chốt Lời — tự động dựa trên danh mục."""
        # ── Header ───────────────────────────────────────────
        ttk.Separator(S).pack(fill="x", padx=20, pady=(10, 0))
        ep_hdr = tk.Frame(S, bg=BG)
        ep_hdr.pack(fill="x", padx=20, pady=(8, 0))
        tk.Label(ep_hdr, text="📊 PHÂN TÍCH CẮT LỖ / CHỐT LỜI",
                 font=("Segoe UI", 11, "bold"), fg=GOLD, bg=BG, anchor="w"
                 ).pack(side="left")
        tk.Label(ep_hdr,
                 text="  Nến Nhật · RSI · MACD · Bollinger · HT/KC",
                 font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG
                 ).pack(side="left", pady=(3, 0))
        tk.Button(ep_hdr, text="🔄 Làm mới",
                  font=("Segoe UI", 8), bg=BG_ENTRY, fg=TEXT_DIM,
                  activebackground=BORDER, relief="flat", bd=0,
                  cursor="hand2", padx=10, pady=4,
                  command=self._run_exit_analysis
                  ).pack(side="right")

        # ── Bảng vị thế danh mục ─────────────────────────────
        pos_hdr = tk.Frame(S, bg=BG)
        pos_hdr.pack(fill="x", padx=20, pady=(8, 2))
        tk.Label(pos_hdr, text="📁 Vị thế đang nắm giữ",
                 font=("Segoe UI", 9, "bold"), fg=ENTRY_COLOR, bg=BG, anchor="w"
                 ).pack(side="left")
        self._ep_pos_note = tk.Label(pos_hdr,
                 text="— chưa có vị thế cho mã này —",
                 font=("Segoe UI", 8, "italic"), fg=TEXT_DIM, bg=BG)
        self._ep_pos_note.pack(side="left", padx=(10, 0), pady=(2, 0))

        pos_frame = tk.Frame(S, bg=BG_CARD)
        pos_frame.pack(fill="x", padx=20, pady=(0, 0))
        pos_cols = ("Ngày vào", "Giá vào", "Số CP", "Giá TT", "Lãi / Lỗ (%)", "Tiền L/L", "Khuyến nghị", "Ghi chú")
        pos_sty = ttk.Style()
        pos_sty.configure("POS.Treeview",
                           background=BG_CARD, foreground=TEXT,
                           fieldbackground=BG_CARD,
                           rowheight=30, font=("Segoe UI", 10))
        pos_sty.configure("POS.Treeview.Heading",
                           background=BG_ENTRY, foreground=ENTRY_COLOR,
                           font=("Segoe UI", 9, "bold"), relief="flat")
        pos_sty.map("POS.Treeview",
                    background=[("selected", ENTRY_COLOR + "44")],
                    foreground=[("selected", TEXT)])
        self._ep_pos_tree = ttk.Treeview(
            pos_frame, columns=pos_cols, show="headings",
            height=3, style="POS.Treeview", selectmode="browse")
        pos_cw = {"Ngày vào": 105, "Giá vào": 115, "Số CP": 75,
                  "Giá TT": 115, "Lãi / Lỗ (%)": 105, "Tiền L/L": 130,
                  "Khuyến nghị": 200, "Ghi chú": 160}
        for c in pos_cols:
            self._ep_pos_tree.heading(c, text=c)
            self._ep_pos_tree.column(c, width=pos_cw[c], anchor="center")
        self._ep_pos_tree.tag_configure("profit", foreground=GREEN)
        self._ep_pos_tree.tag_configure("loss",   foreground=RED)
        self._ep_pos_tree.tag_configure("hold",   foreground=GOLD)
        self._ep_pos_tree.tag_configure("neutral",foreground=TEXT_DIM)
        _pos_vbar = ttk.Scrollbar(pos_frame, orient="vertical",
                                   command=self._ep_pos_tree.yview)
        self._ep_pos_tree.configure(yscrollcommand=_pos_vbar.set)
        _pos_vbar.pack(side="right", fill="y", padx=(0, 4), pady=4)
        self._ep_pos_tree.pack(side="left", fill="x", expand=True, padx=(4, 0), pady=4)
        self._ep_pos_tree.bind("<<TreeviewSelect>>", self._on_pos_select)
        self._ep_positions = []

        # ── Nhập tay giá vào ──────────────────────────────────
        ep_manual = tk.Frame(S, bg=BG_CARD)
        ep_manual.pack(fill="x", padx=20, pady=(2, 0))
        ep_mi = tk.Frame(ep_manual, bg=BG_CARD)
        ep_mi.pack(padx=14, pady=8, fill="x")
        tk.Label(ep_mi, text="📌 Nhập giá vào thủ công:",
                 font=("Segoe UI", 9, "bold"), fg=TEXT_DIM, bg=BG_CARD
                 ).grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._ep_entry_price = tk.StringVar()
        tk.Entry(ep_mi, textvariable=self._ep_entry_price,
                 font=("Consolas", 11, "bold"), bg=BG_ENTRY, fg=ACCENT,
                 insertbackground=ACCENT, relief="flat", bd=0,
                 width=14, justify="center"
                 ).grid(row=0, column=1, ipady=5, padx=(0, 12))
        tk.Button(ep_mi, text="🔬 Phân tích",
                  font=("Segoe UI", 9, "bold"),
                  bg=GOLD, fg="#000", activebackground="#b8860b",
                  relief="flat", bd=0, cursor="hand2", padx=12, pady=4,
                  command=self._run_exit_analysis
                  ).grid(row=0, column=2, padx=(0, 6))
        tk.Label(ep_mi,
                 text="(để trống = chỉ phân tích kỹ thuật)",
                 font=("Segoe UI", 8, "italic"), fg=TEXT_DIM, bg=BG_CARD
                 ).grid(row=0, column=3, sticky="w", padx=(4, 0))

        # ── Verdict banner — thiết kế lại: 2 dòng, rõ ràng ───
        vb_frame = tk.Frame(S, bg=BG_CARD)
        vb_frame.pack(fill="x", padx=20, pady=(8, 4))
        vb_inner = tk.Frame(vb_frame, bg=BG_CARD)
        vb_inner.pack(expand=True, pady=10)

        self._ep_verdict_icon_var = tk.StringVar(value="—")
        self._ep_verdict_icon_lbl = tk.Label(
            vb_inner, textvariable=self._ep_verdict_icon_var,
            font=("Segoe UI", 26), fg=TEXT_DIM, bg=BG_CARD)
        self._ep_verdict_icon_lbl.pack(side="left", padx=(20, 8))

        vb_txt = tk.Frame(vb_inner, bg=BG_CARD)
        vb_txt.pack(side="left", padx=(0, 20))
        self._ep_verdict_main_var = tk.StringVar(value="Chưa phân tích")
        self._ep_verdict_main_lbl = tk.Label(
            vb_txt, textvariable=self._ep_verdict_main_var,
            font=("Segoe UI", 18, "bold"), fg=TEXT_DIM, bg=BG_CARD, anchor="w")
        self._ep_verdict_main_lbl.pack(anchor="w")
        self._ep_verdict_sub_var = tk.StringVar(value="")
        tk.Label(vb_txt, textvariable=self._ep_verdict_sub_var,
                 font=("Segoe UI", 10), fg=TEXT_DIM, bg=BG_CARD, anchor="w"
                 ).pack(anchor="w", pady=(2, 0))
        # Giữ alias cũ để _update_exit_panel không lỗi
        self._ep_verdict_var = self._ep_verdict_main_var
        self._ep_verdict_lbl = self._ep_verdict_main_lbl

        # ── Separator + Indicator cards: 2 hàng × 3 cột ──────
        pt_outer = tk.Frame(S, bg=BG)
        pt_outer.pack(fill="x", padx=20, pady=(2, 4))

        # Hàng 1: giá cắt lỗ, chốt lời 50%, chốt lời 100%
        pt_row1 = tk.Frame(pt_outer, bg=BG)
        pt_row1.pack(fill="x", pady=(0, 4))
        # Hàng 2: RSI, MACD Hist, %B Bollinger
        pt_row2 = tk.Frame(pt_outer, bg=BG)
        pt_row2.pack(fill="x")

        pt_labels_r1 = ["🛑 Cắt Lỗ tối đa", "🎯 Chốt Lời (50%)", "🎯 Chốt Lời (100%)"]
        pt_labels_r2 = ["📊 RSI", "📈 MACD Hist", "🎯 %B Bollinger"]
        self._ep_pt_vars = {}
        self._ep_pt_lbls = {}
        self._ep_pt_cards = {}

        for row_frame, row_labels in [(pt_row1, pt_labels_r1), (pt_row2, pt_labels_r2)]:
            for i, lbl in enumerate(row_labels):
                row_frame.columnconfigure(i, weight=1)
                card = tk.Frame(row_frame, bg=BG_CARD)
                card.grid(row=0, column=i, sticky="nsew", padx=4)
                tk.Label(card, text=lbl, font=("Segoe UI", 8, "bold"),
                         fg=TEXT_DIM, bg=BG_CARD).pack(pady=(8, 2))
                vv = tk.StringVar(value="—")
                cl = tk.Label(card, textvariable=vv,
                              font=("Segoe UI", 13, "bold"), fg=TEXT_DIM, bg=BG_CARD)
                cl.pack(pady=(0, 10))
                self._ep_pt_vars[lbl] = vv
                self._ep_pt_lbls[lbl] = cl
                self._ep_pt_cards[lbl] = card

        # Gắn Tooltips giải thích thuật ngữ (Mentor Mode)
        InfoTooltip(self._ep_pt_cards.get("📊 RSI"), "📊 Phân tích RSI (Sức mạnh)", 
                    "Chỉ số đo lường xung lượng thị trường (0-100):\n\n"
                    "• Nhỏ hơn 30 (Màu xanh): QUÁ BÁN. Giá đã rơi quá đà, phe bán kiệt sức, sắp có thể nảy lên.\n"
                    "• Lớn hơn 70 (Màu đỏ): QUÁ MUA. Giá tăng quá nóng, rủi ro ăn xả hàng cực lớn.\n"
                    "• 40 - 60: Cân bằng, giằng co vô định.")
        InfoTooltip(self._ep_pt_cards.get("📈 MACD Hist"), "📈 MACD Histogram (Động lượng)", 
                    "Đo lường Mức độ chênh lệch cung cầu:\n\n"
                    "• Cột (+) màu xanh: Khe cửa hẹp mở ra. Phe Mua đang chiếm lợi thế. Cột càng cao, đà tăng càng khỏe.\n"
                    "• Cột (-) màu đỏ: Bão tố buông xuống. Phe Bán tàn sát mặt trận.\n"
                    "• Giao cắt tăm tối (- sang +): Tín hiệu đảo chiều đánh lén lên trên.")
        InfoTooltip(self._ep_pt_cards.get("🎯 %B Bollinger"), "🎯 Vị trí Bollinger (%B)", 
                    "La bàn định vị giá so với Dải băng (0.0 -> 1.0):\n\n"
                    "• Chạm 0.0 hoặc âm: Giá rớt đáy băng (Đạp quá lố rát mặt).\n"
                    "• Ngưỡng 0.5: Trục tâm cân bằng giữa.\n"
                    "• Chạm 1.0 hoặc hơn: Đụng vách trần đỉnh băng (Làm mồi cho phe chốt lời).")

        # ── Detail signal table — cột mô tả rộng hơn ─────────
        ep_sig_hdr = tk.Frame(S, bg=BG)
        ep_sig_hdr.pack(fill="x", padx=20, pady=(8, 2))
        self._ep_sig_title = tk.Label(
            ep_sig_hdr, text="📋 Chi tiết tín hiệu kỹ thuật (Hover để xem giải thích)",
            font=("Segoe UI", 9, "bold"), fg=GOLD, bg=BG, anchor="w", cursor="hand2")
        self._ep_sig_title.pack(side="left")
        
        InfoTooltip(self._ep_sig_title, "📋 Bảng Chấm Điểm Hành Vi", 
                    "Máy quét (Scanner) bới móc điểm yếu của cổ phiếu qua:\n\n"
                    "1. Nến Nhật (Hammer, Engulfing, Three Black Crows...)\n"
                    "2. Nhịp thở chỉ báo (RSI, MACD)\n"
                    "3. Các bẫy giá hỗ trợ/kháng cự\n\n"
                    "Mỗi tín hiệu xấu cộng điểm bán, tín hiệu tốt trừ điểm. Tổng (Net) dương mạnh là BÁN, âm mạnh là MUA.", fg=GOLD)

        tk.Label(ep_sig_hdr,
                 text="  (↑ tín hiệu mua | ↓ tín hiệu bán | → trung lập)",
                 font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG
                 ).pack(side="left", pady=(2, 0))

        sig_frame = tk.Frame(S, bg=BG_CARD)
        sig_frame.pack(fill="x", padx=20, pady=(0, 4))
        ep_cols = ("Chỉ số / Mô hình", "Tín hiệu", "Điểm")
        ep_sty = ttk.Style()
        ep_sty.configure("EP.Treeview",
                          background=BG_CARD, foreground=TEXT,
                          fieldbackground=BG_CARD,
                          rowheight=26, font=("Segoe UI", 9))
        ep_sty.configure("EP.Treeview.Heading",
                          background=BG_ENTRY, foreground=GOLD,
                          font=("Segoe UI", 9, "bold"), relief="flat")
        ep_sty.map("EP.Treeview",
                   background=[("selected", GOLD + "33")],
                   foreground=[("selected", TEXT)])
        self._ep_tree = ttk.Treeview(
            sig_frame, columns=ep_cols, show="headings",
            height=7, style="EP.Treeview")
        ep_cw = {"Chỉ số / Mô hình": 620, "Tín hiệu": 130, "Điểm": 80}
        for c in ep_cols:
            self._ep_tree.heading(c, text=c)
            self._ep_tree.column(c, width=ep_cw[c], anchor="w" if c == "Chỉ số / Mô hình" else "center")
        self._ep_tree.tag_configure("sell",    foreground=RED)
        self._ep_tree.tag_configure("buy",     foreground=GREEN)
        self._ep_tree.tag_configure("neutral", foreground=TEXT_DIM)
        self._ep_tree.tag_configure("header",  foreground=ENTRY_COLOR)
        self._ep_tree.tag_configure("summary", foreground=ACCENT,
                                    font=("Segoe UI", 9, "bold"))
        _ep_vbar = ttk.Scrollbar(sig_frame, orient="vertical",
                                  command=self._ep_tree.yview)
        self._ep_tree.configure(yscrollcommand=_ep_vbar.set)
        _ep_vbar.pack(side="right", fill="y", padx=(0, 4), pady=4)
        self._ep_tree.pack(side="left", fill="x", expand=True, padx=(4, 0), pady=4)

        # ── Mentor note ───────────────────────────────────────
        self._ep_mentor_var = tk.StringVar(value="")
        self._ep_mentor_lbl = tk.Label(
            S, textvariable=self._ep_mentor_var,
            font=("Segoe UI", 9, "italic"), fg=GOLD, bg=BG_CARD,
            anchor="w", wraplength=1200, justify="left",
            padx=16, pady=8)
        self._ep_mentor_lbl.pack(fill="x", padx=20, pady=(0, 18))

    # ── Load portfolio positions for ticker ───────────────────
    def _ep_load_positions(self, ticker):
        """Điền bảng vị thế danh mục cho mã hiện tại."""
        if not getattr(self, '_ep_pos_tree', None) or not self._ep_pos_tree.winfo_exists():
            return
            
        for i in self._ep_pos_tree.get_children():
            self._ep_pos_tree.delete(i)
        self._ep_positions = []

        hits = self._portfolio.for_ticker(ticker)  # list[(idx, pos_dict)]
        info = self._port_prices.get(ticker)        # (close, ht, kc) or None
        close = info[0] if info else None
        ht    = info[1] if info else None
        kc    = info[2] if info else None

        if not hits:
            self._ep_pos_note.config(
                text="(Mã này chưa có trong danh mục — nhập giá vào thủ công bên dưới)")
            return

        self._ep_pos_note.config(text=f"({len(hits)} vị thế — click để xem chi tiết)")

        for idx, pos in hits:
            ep   = pos["entry_price"]
            qty  = pos.get("quantity", 0) or 0
            note = pos.get("note", "")
            if close:
                pnl_pct  = (close - ep) / ep * 100
                pnl_str  = f"{'▲' if pnl_pct >= 0 else '▼'} {abs(pnl_pct):.1f}%"
                money    = (close - ep) * qty if qty > 0 else None
                money_str= f"{money:+,.0f}" if money is not None else "—"
                rec, _   = App._pf_analyze_pos(ep, close, ht, kc)
                tag      = "profit" if pnl_pct >= 0 else "loss"
            else:
                pnl_str = "—"; money_str = "—"; rec = "—"; tag = "neutral"

            iid = f"pos_{idx}"
            self._ep_pos_tree.insert("", "end", iid=iid, tags=(tag,),
                values=(
                    pos["entry_date"],
                    f"{ep:,.0f}",
                    f"{qty:,}" if qty else "—",
                    f"{close:,.0f}" if close else "—",
                    pnl_str,
                    money_str,
                    rec,
                    note,
                ))
            self._ep_positions.append({"iid": iid, "entry_price": ep, "pos": pos})

        # Tự động chọn hàng đầu và phân tích
        children = self._ep_pos_tree.get_children()
        if children:
            self._ep_pos_tree.selection_set(children[0])
            self._ep_pos_tree.focus(children[0])
            self._run_exit_for_entry(self._ep_positions[0]["entry_price"], 
                                     label=self._ep_positions[0]["pos"].get("entry_date", ""), 
                                     ticker=ticker)
        else:
            self._run_exit_for_entry(None, label="Thị trường", ticker=ticker)

    def _on_pos_select(self, event=None):
        """Khi click vào hàng vị thế → phân tích chi tiết cho vị thế đó."""
        sel = self._ep_pos_tree.selection()
        if not sel:
            return
        iid = sel[0]
        ticker = getattr(self, '_ep_current_ticker', None)
        for p in self._ep_positions:
            if p["iid"] == iid:
                self._run_exit_for_entry(p["entry_price"],
                                         label=p["pos"].get("entry_date", ""),
                                         ticker=ticker)
                return

    # ── Core analysis runners ─────────────────────────────────
    def _run_exit_analysis(self):
        """Nút 'Phân tích ngay' / 'Làm mới' — dùng giá nhập tay hoặc vị thế đầu tiên."""
        ticker = getattr(self, '_ep_current_ticker', getattr(self, '_last_raw', ''))
        
        # Ưu tiên giá nhập tay
        ep_raw = self._ep_entry_price.get().strip().replace(",", ".")
        try:
            entry_price = float(ep_raw) if ep_raw else None
        except ValueError:
            self.sv.set("⚠️  Giá vào lệnh không hợp lệ!"); return

        if entry_price is not None:
            self._run_exit_for_entry(entry_price, label="Nhập tay", ticker=ticker)
        else:
            # Lấy vị thế đang chọn trong bảng, hoặc vị thế đầu tiên
            sel = self._ep_pos_tree.selection()
            if sel:
                iid = sel[0]
                for p in self._ep_positions:
                    if p["iid"] == iid:
                        self._run_exit_for_entry(p["entry_price"],
                                                 label=p["pos"].get("entry_date", ""),
                                                 ticker=ticker)
                        return
            # Không có vị thế → phân tích thuần kỹ thuật
            self._run_exit_for_entry(None, label="Thị trường", ticker=ticker)

    def _run_exit_for_entry(self, entry_price, label="", ticker=None):
        """Chạy ExitAnalyzer và cập nhật panel với entry_price cho trước."""
        if ticker:
            hist = getattr(self, '_port_hist', {}).get(ticker)
            prices = getattr(self, '_port_prices', {}).get(ticker)
            if hist is None or prices is None:
                self._ep_verdict_main_var.set(f"⚠️  Dữ liệu cho {ticker} chưa sẵn sàng!")
                self._ep_verdict_main_lbl.config(fg=ORANGE)
                self._ep_verdict_icon_var.set("⏳")
                self._ep_verdict_sub_var.set("Bấm nút 🔍 PHÂN TÍCH ở màn hình chính để tải dữ liệu lịch sử.")
                return
            ht, kc = prices[1], prices[2]
        else:
            hist = getattr(self, '_last_hist', None)
            if hist is None:
                self._ep_verdict_main_var.set("⚠️  Chưa có dữ liệu")
                self._ep_verdict_main_lbl.config(fg=ORANGE)
                self._ep_verdict_icon_var.set("⏳")
                self._ep_verdict_sub_var.set("Bấm nút 🔍 PHÂN TÍCH ở màn hình chính.")
                return
            ht  = self._rr_data.get('ht')
            kc  = self._rr_data.get('kc')
            ticker = getattr(self, '_last_raw', '')

        r   = ExitAnalyzer.analyze(hist, entry_price, ht, kc)
        title  = f"{ticker}" + (f"  ·  Vào: {label}" if label else "")
        self._update_exit_panel(r, title)

    # ── Update UI ─────────────────────────────────────────────
    def _update_exit_panel(self, r, title=""):
        verdict = r['verdict']
        close   = r['close']

        # Verdict banner — icon + main + sub
        if 'CẮT LỖ' in verdict or 'BÁN CẮT LỖ' in verdict or 'BÁN KỸ THUẬT' in verdict or 'HẠ TỶ TRỌNG' in verdict:
            vc = RED;    icon = "✂️";  note = "Cơ sở bảo vệ vốn hàng đầu!" if 'CẮT LỖ' in verdict else "Giá đang suy yếu hoặc gặp cản, nên giảm rủi ro."
        elif 'CHỐT LỜI' in verdict:
            vc = GREEN;  icon = "🎯";  note = "Đã đạt mục tiêu lợi nhuận"
        elif 'MUA THÊM' in verdict:
            vc = ACCENT; icon = "📈"; note = "Cơ hội tích lũy thêm"
        else:
            vc = GOLD;   icon = "⏸️";  note = "Chờ tín hiệu rõ hơn"

        pnl_part = f"  ·  Lãi/Lỗ: {r['pnl_pct']:+.1f}%" if r['pnl_pct'] is not None else ""
        sub_text = f"Giá: {close:,.0f} VNĐ{pnl_part}   ·   {note}"
        if title:
            sub_text = f"{title}   ·   {sub_text}"

        self._ep_verdict_icon_var.set(icon)
        self._ep_verdict_icon_lbl.config(fg=vc)
        self._ep_verdict_main_var.set(verdict)
        self._ep_verdict_main_lbl.config(fg=vc)
        self._ep_verdict_sub_var.set(sub_text)

        # Indicator cards — dùng key mới
        def _set(lbl, val, color):
            self._ep_pt_vars[lbl].set(val)
            self._ep_pt_lbls[lbl].config(fg=color)
        _set("🛑 Cắt Lỗ tối đa",  f"{r['sl_price']:,.0f} VNĐ", RED)
        _set("🎯 Chốt Lời (50%)",  f"{r['tp1']:,.0f} VNĐ",      GREEN)
        _set("🎯 Chốt Lời (100%)", f"{r['tp2']:,.0f} VNĐ",      GREEN)
        rsi_c = RED if r['rsi'] >= 70 else (GREEN if r['rsi'] <= 30 else TEXT)
        _set("📊 RSI",             f"{r['rsi']:.1f}",             rsi_c)
        _set("📈 MACD Hist",       f"{r['macd_h']:+.3f}",
             GREEN if r['macd_h'] > 0 else RED)
        _set("🎯 %B Bollinger",    f"{r['pct_b']:.2f}",
             RED if r['pct_b'] >= 0.8 else (GREEN if r['pct_b'] <= 0.2 else TEXT))

        # Update sig table title
        self._ep_sig_title.config(
            text=f"📋 Chi tiết tín hiệu  {'— ' + title if title else ''}")

        # Detail tree
        for i in self._ep_tree.get_children():
            self._ep_tree.delete(i)

        pats = r['patterns']
        if pats:
            for name, side, strength in pats:
                side_txt = {"buy": "↑ Tăng", "sell": "↓ Giảm",
                            "neutral": "→ Trung lập"}.get(side, side)
                stars = "★" * strength + "☆" * (3 - strength)
                self._ep_tree.insert("", "end",
                    values=(f"🕯 Mô hình nến: {name}", side_txt, stars),
                    tags=(side,))
        else:
            self._ep_tree.insert("", "end",
                values=("🕯 Không phát hiện mô hình nến đặc biệt", "—", "—"),
                tags=("neutral",))

        for label, side in r['reasons']:
            side_txt = {"buy": "↑ Tăng", "sell": "↓ Giảm",
                        "neutral": "→ Trung lập"}.get(side, side)
            pts = ("+" + str(r['buy_score']) if side == 'buy'
                   else "-" + str(r['sell_score']) if side == 'sell' else "—")
            self._ep_tree.insert("", "end",
                values=(label, side_txt, pts), tags=(side,))

        # Summary row
        self._ep_tree.insert("", "end",
            values=(f"── TỔNG KẾT: MUA +{r['buy_score']}  /  BÁN -{r['sell_score']}  /  Net = {r['net_score']:+d}",
                    verdict, ""),
            tags=("sell" if r['net_score'] > 0 else
                  "buy"  if r['net_score'] < 0 else "neutral",))

        # Mentor note
        mentor_map = {
            'CẮT LỖ':           "⚠️  Mentor: Nguyên tắc số 1 — Cắt lỗ để bảo vệ vốn! Đừng để cảm xúc giữ lại cổ phiếu thua lỗ. Không có khoản đầu tư nào đáng để mất hơn 10% vốn.",
            'BÁN CẮT LỖ':       "⚠️  Mentor: Kỹ thuật xấu và bạn đang lỗ. Hãy dứt khoát đứng ngoài!",
            'HẠ TỶ TRỌNG':      "🛡️  Mentor: Cổ phiếu mất luân chuyển dòng tiền hoặc chạm cản lúc bạn đang lỗ. Bán thu về 50% tiền để có vị thế tâm lý tốt.",
            'BÁN KỸ THUẬT':     "🛑  Mentor: Giá kề sát cản cứng, cửa vượt rất hẹp. Đừng ôm hy vọng cổ phiếu sẽ đi hình chữ V qua cản khi có lực bán táng xuống.",
            'CHỐT LỜI':         "🎯  Mentor: Lợi nhuận chưa chốt chỉ là con số trên giấy. Hãy chốt 50–100% khi đạt mục tiêu. Không ai phá sản vì chốt lời quá sớm!",
            'CHỐT LỜI 1 PHẦN': "💡  Mentor: Tín hiệu chưa rõ — chốt 30–50% vị thế để khoá lợi nhuận, giữ phần còn lại nếu xu hướng vẫn mạnh.",
            'MUA THÊM':         "📈  Mentor: Tín hiệu tích cực — có thể xem xét tăng vị thế 20–30% nếu nằm trong kế hoạch. Nhớ quản lý rủi ro!",
            'GIỮ NGUYÊN':       "⏸  Mentor: Chưa có tín hiệu rõ ràng. Kiên nhẫn là đức tính của nhà đầu tư giỏi. Không hành động cũng là một quyết định đúng.",
        }
        self._ep_mentor_var.set(mentor_map.get(verdict, ""))


    # ── ACTIONS ───────────────────────────────────────────────
    def _go(self):
        t = self.tv.get().strip()
        if not t: self.sv.set("⚠️  Nhập mã trước!"); return
        df = self.date_from.get().strip()
        dt = self.date_to.get().strip()
        try:    n = max(1, int(self.n_days_v.get()))
        except: n = 10
        self.btn.config(state="disabled", text="  ⏳  Đang chạy ...")
        self.pb.start(12)
        self.sv.set(f"🔄  Đang phân tích {t.upper()} ({df} → {dt}) ...")
        self._reset_stats()
        threading.Thread(target=run_analysis,
                         args=(t, df, dt, n, self._done), daemon=True).start()

    def _done(self, r): self.after(0, lambda: self._finish(r))

    def _finish(self, r):
        self.pb.stop()
        self.btn.config(state="normal", text="  🔍  PHÂN TÍCH  ")
        if r != "ok": self.sv.set("⚠️  Có lỗi — xem log bên dưới.")

    def _set_6mo(self):
        t = datetime.now()
        self.date_from.set((t - timedelta(days=182)).strftime("%d/%m/%Y"))
        self.date_to.set(t.strftime("%d/%m/%Y"))

    def _set_1yr(self):
        t = datetime.now()
        self.date_from.set((t - timedelta(days=365)).strftime("%d/%m/%Y"))
        self.date_to.set(t.strftime("%d/%m/%Y"))

    def _reset(self):
        self._clear_canvas()
        self.ph.pack(fill="x")
        self._reset_stats()
        self._clear_table()
        self.sv.set("⏸  Đã reset.")

    # ── THEME TOGGLE ──────────────────────────────────────────
    def _toggle_theme(self):
        self._dark_mode = not self._dark_mode
        old_t = LIGHT_THEME if self._dark_mode else DARK_THEME
        new_t = DARK_THEME  if self._dark_mode else LIGHT_THEME
        remap = {old_t[k].lower(): new_t[k] for k in new_t}

        # Cập nhật global vars để widget mới được tạo sau này dùng đúng màu
        import stock_gui as _m
        for k, v in new_t.items():
            setattr(_m, k, v)
            globals()[k] = v

        # Recolor toàn bộ widget
        self._recolor_all(self, remap)

        # Cập nhật canvas nền chính
        self._master_canvas.configure(bg=new_t["BG"])

        # Cập nhật ttk styles
        sty = self._sty
        sty.configure("Dark.Treeview",
                       background=new_t["BG_CARD"], foreground=new_t["TEXT"],
                       fieldbackground=new_t["BG_CARD"])
        sty.configure("Dark.Treeview.Heading",
                       background=new_t["BG_ENTRY"], foreground=new_t["TEXT_DIM"])
        sty.configure("P.Horizontal.TProgressbar",
                       troughcolor=new_t["BG_CARD"], background=ACCENT)

        # Cập nhật nút toggle
        self._theme_btn.config(
            text="🌙 Tối" if self._dark_mode else "☀️ Sáng",
            bg=new_t["BG_ENTRY"], fg=new_t["TEXT_DIM"],
            activebackground=new_t["BORDER"])

    def _recolor_all(self, widget, remap):
        """Đệ quy đổi màu tất cả widget theo remap dict."""
        attrs = ("background", "foreground", "activebackground",
                 "activeforeground", "insertbackground", "selectbackground",
                 "highlightbackground", "troughcolor", "buttonbackground")
        for attr in attrs:
            try:
                cur = widget.cget(attr)
                if isinstance(cur, str) and cur.lower() in remap:
                    widget.config(**{attr: remap[cur.lower()]})
            except (tk.TclError, AttributeError):
                pass
        for child in widget.winfo_children():
            self._recolor_all(child, remap)

    # ── TABLE ─────────────────────────────────────────────────
    def _update_table(self, hist, n_days=10):
        self._clear_table()
        rows = hist[['Open', 'High', 'Low', 'Close', 'Volume']].tail(n_days).copy()
        prev_idx   = hist.index.get_loc(rows.index[0])
        prev_close = hist['Close'].iloc[prev_idx - 1] if prev_idx > 0 else None
        for dt, row in rows.iterrows():
            ds  = dt.strftime("%d/%m/%Y") if hasattr(dt, "strftime") else str(dt)[:10]
            chg = ""; tag = "flat"
            if prev_close and prev_close > 0:
                pct = (row['Close'] - prev_close) / prev_close * 100
                chg = f"{'▲' if pct>=0 else '▼'} {abs(pct):.2f}%"
                tag = "up" if pct >= 0 else "down"
            self.tree.insert("", "end", values=(
                ds, f"{row['Open']:,.0f}", f"{row['High']:,.0f}",
                f"{row['Low']:,.0f}", f"{row['Close']:,.0f}",
                f"{int(row['Volume']):,}", chg,
            ), tags=(tag,))
            prev_close = row['Close']
        self.tree.config(height=min(max(1, len(rows)), 15))
        # scroll xuống dòng mới nhất
        ch = self.tree.get_children()
        if ch: self.tree.see(ch[-1])

    def _clear_table(self):
        for i in self.tree.get_children(): self.tree.delete(i)

    # ── PORTFOLIO METHODS ──────────────────────────────────
    def _pf_add(self):
        ticker = self._pf_ticker.get().strip().upper()
        date   = self._pf_date.get().strip()
        price  = self._pf_price.get().strip().replace(",", ".")
        qty    = self._pf_qty.get().strip()
        note   = self._pf_note.get().strip()
        if not ticker:
            self.sv.set("⚠️  Nhập mã CP vào lệnh!"); return
        try:
            datetime.strptime(date, "%d/%m/%Y")
        except ValueError:
            self.sv.set("⚠️  Ngày vào sai định dạng DD/MM/YYYY!"); return
        try:
            ep = float(price)
            if ep <= 0: raise ValueError
        except ValueError:
            self.sv.set("⚠️  Giá vào không hợp lệ!"); return
        self._portfolio.add(ticker, date, ep, qty, note)
        self._pf_ticker.set("")
        self._pf_price.set("")
        self._pf_qty.set("")
        self._pf_note.set("")
        self._pf_refresh_table()
        self.sv.set(f"✅  Đã thêm {ticker} @ {ep:,.0f} VNĐ vào danh mục.")

    def _pf_remove_selected(self):
        sel = self.pf_tree.selection()
        if not sel:
            self.sv.set("⚠️  Chọn dòng muốn xóa trước."); return
        indices = sorted([int(s) for s in sel], reverse=True)
        for idx in indices:
            self._portfolio.remove(idx)
        self._pf_refresh_table()
        self.sv.set(f"✅  Đã xóa {len(indices)} vị thế.")

    @staticmethod
    def _pf_analyze_pos(entry_price, close, ht, kc):
        if close is None:
            return "—", "neutral"
        pnl = (close - entry_price) / entry_price * 100
        if pnl <= -7:
            return f"✂️ CẮT LỖ ({pnl:+.1f}%)", "loss"
        if pnl >= 15 or (kc and close >= kc * 0.98 and pnl > 0):
            return f"🎯 CHỐT LỜI ({pnl:+.1f}%)", "profit"
        if kc and close >= kc * 0.98 and pnl <= 0:
            return f"🛑 BÁN HẠ ({pnl:+.1f}%)", "loss"
        if ht and close <= ht * 1.05:
            return f"📊 GIỮ — GẦN HT ({pnl:+.1f}%)", "hold"
        return f"📊 GIỮ NGUYÊN ({pnl:+.1f}%)", "hold"

    def _pf_refresh_table(self):
        for i in self.pf_tree.get_children():
            self.pf_tree.delete(i)
        for idx, pos in enumerate(self._portfolio.all):
            ticker = pos["ticker"]
            ep     = pos["entry_price"]
            info   = self._port_prices.get(ticker)
            if info:
                close, ht, kc = info
                cur_str = f"{close:,.0f}"
                pnl     = (close - ep) / ep * 100
                arrow   = "\u25b2" if pnl >= 0 else "\u25bc"
                pnl_str = f"{arrow} {abs(pnl):.1f}%"
                
                qty = pos.get("quantity") or 0
                if qty > 0:
                    money_pnl = (close - ep) * qty
                    money_str = f"{money_pnl:+,.0f}"
                else:
                    money_str = "—"
                    
                rec, tag = self._pf_analyze_pos(ep, close, ht, kc)
            else:
                cur_str = "—"; pnl_str = "—"; money_str = "—"; rec = "—"; tag = "neutral"
            self.pf_tree.insert("", "end",
                text=str(idx), iid=str(idx),
                values=(
                    ticker,
                    pos["entry_date"],
                    f"{ep:,.0f}",
                    f"{pos['quantity']:,}" if pos.get("quantity") else "—",
                    cur_str, pnl_str, money_str, rec,
                    pos.get("note", ""),
                ),
                tags=(tag,))

    def _on_pf_select(self, event=None):
        sel = self.pf_tree.selection()
        if not sel: return
        try:
            idx = int(sel[0])
            pos = self._portfolio.all[idx]
            ticker = pos["ticker"]
            
            # Khởi tạo popup nếu chưa có hoặc đã bị đóng
            if not getattr(self, '_ep_window', None) or not self._ep_window.winfo_exists():
                self._ep_window = tk.Toplevel(self)
                self._ep_window.title(f"Phân Tích Cắt Lỗ / Chốt Lời")
                self._ep_window.geometry("1000x800")
                self._ep_window.configure(bg=BG)
                self._build_exit_panel(self._ep_window)
            
            self._ep_current_ticker = ticker
            self._ep_window.title(f"Phân Tích Cắt Lỗ / Chốt Lời - {ticker}")
            self._ep_window.lift()
            self._ep_window.focus_force()
            
            self._ep_pos_note.config(text=f"— Đang xem {ticker} —")
            self._ep_load_positions(ticker)
            
        except Exception as e:
            self._log(f"Select error: {e}")

    # ── STATS ───────────────────────────────────────────────
    def _set_stat(self, k, v, c): self._sv[k].set(v); self._sl[k].config(fg=c)
    def _reset_stats(self):
        for v in self._sv.values(): v.set("—")
        for l in self._sl.values(): l.config(fg=TEXT_DIM)

    # ── CHART (main thread) ───────────────────────────────────
    def _poll_chart(self):
        try:
            d = chart_q.get_nowait(); self._render(d)
        except queue.Empty: pass
        aid = self.after(200, self._poll_chart)
        self._after_ids.append(aid)

    def _render(self, d):
        try:
            import mplfinance as mpf
            raw  = d["raw"];  hist = d["hist"]
            # Lưu lại để exit panel dùng
            self._last_hist = hist
            self._last_raw  = raw
            sup  = d["sup"];  res  = d["res"]
            hm   = d["hm"];   close= d["close"]
            ht   = d["ht"];   kc   = d["kc"]
            rr   = d["rr"];   msg  = d["msg"]

            # Cập nhật stat cards
            self._set_stat("Giá hiện tại",       f"{close:,.0f}", ACCENT)
            self._set_stat("Hỗ trợ gần nhất",    f"{ht:,.0f}",   "#3b82f6")
            self._set_stat("Kháng cự gần nhất",  f"{kc:,.0f}",   RED)
            self._set_stat("Risk / Reward",       f"1 : {rr:.1f}", GREEN if rr>=2 else RED)
            self._rr_data     = dict(ht=ht, kc=kc, close=close, rr=rr)
            self._levels_data = dict(sup=sup, res=res, close=close, ht=ht, kc=kc)
            self._sig_key = d["signal"]   # cập nhật để SignalTooltip dùng
            self._set_stat("Tín hiệu",            d["signal"],    d["sig_color"])
            ratio = d["last_vol"]/d["avg_vol"] if d["avg_vol"] else 0
            self._vol_ratio  = ratio          # cập nhật để tooltip dùng
            self._cur_ticker = d["raw"]       # cập nhật mã hiện tại
            self._set_stat("Volume so TB20",      f"x{ratio:.1f}", GREEN if d["vol_surge"] else TEXT_DIM)

            # Cập nhật bảng
            self._update_table(hist, d.get("n_days", 10))

            # Xoá canvas cũ
            self._clear_canvas()
            self.ph.pack_forget()

            # Vẽ biểu đồ
            all_l  = sup + res
            colors = ["#3b82f6"] * len(sup) + [RED] * len(res)
            apds   = []
            if hm.notna().any():
                apds.append(mpf.make_addplot(hm, type="scatter",
                             markersize=120, marker="^", color=GOLD))

            mc  = mpf.make_marketcolors(up=GREEN, down=RED, edge="inherit",
                                        wick={"up": GREEN, "down": RED},
                                        volume={"up": GREEN+"55", "down": RED+"55"})
            sty = mpf.make_mpf_style(
                marketcolors=mc, facecolor=BG, edgecolor=BORDER,
                gridcolor=BORDER, gridstyle=":", figcolor=BG,
                rc={"axes.labelcolor": TEXT_DIM, "xtick.color": TEXT_DIM,
                    "ytick.color": TEXT_DIM, "text.color": TEXT})
            kw = dict(type="candle", style=sty,
                      title=f"\n  {raw}  ·  {self.date_from.get()} → {self.date_to.get()}",
                      ylabel="Giá (VNĐ)", volume=True, ylabel_lower="KL",
                      hlines=dict(hlines=all_l, colors=colors,
                                  linestyle="--", linewidths=1.2, alpha=0.7),
                      returnfig=True, figsize=(14, 6))
            if apds: kw["addplot"] = apds

            fig, axs = mpf.plot(hist, **kw)
            fig.patch.set_facecolor(BG)
            axs[0].set_facecolor(BG)
            axs[0].title.set_color(TEXT)
            axs[0].title.set_fontsize(10)
            for l in sup:
                axs[0].text(0, l, f" {l:,.0f}", transform=axs[0].get_yaxis_transform(),
                            va="bottom", color="#3b82f6", fontsize=8, fontweight="bold")
            for l in res:
                axs[0].text(0, l, f" {l:,.0f}", transform=axs[0].get_yaxis_transform(),
                            va="bottom", color=RED, fontsize=8, fontweight="bold")

            # ── Đường giá hiện tại ─────────────────────────────
            axs[0].axhline(y=close, color=GOLD, linewidth=1.2,
                           linestyle="-", alpha=0.85, zorder=5)
            axs[0].annotate(
                f" ▶ {close:,.0f} ",
                xy=(1, close), xycoords=("axes fraction", "data"),
                fontsize=8, fontweight="bold",
                color=BG, backgroundcolor=GOLD,
                va="center", ha="left",
                annotation_clip=False,
                bbox=dict(boxstyle="round,pad=0.25", fc=GOLD, ec=GOLD, lw=0),
            )

            # ── Đường vào lệnh danh mục ─────────────────
            self._port_prices[raw] = (close, ht, kc)
            for _, pos in self._portfolio.for_ticker(raw):
                ep  = pos["entry_price"]
                edt = pos["entry_date"]
                pnl = (close - ep) / ep * 100
                ecol = GREEN if pnl >= 0 else RED
                axs[0].axhline(y=ep, color=ENTRY_COLOR, linewidth=1.0,
                               linestyle="-.", alpha=0.9, zorder=4)
                axs[0].annotate(
                    f" \u25ba V\u00e0o {edt}  {ep:,.0f}  ({pnl:+.1f}%) ",
                    xy=(0.01, ep), xycoords=("axes fraction", "data"),
                    fontsize=7.5, fontweight="bold", color="#fff",
                    va="center", ha="left", annotation_clip=False,
                    bbox=dict(boxstyle="round,pad=0.2",
                              fc=ENTRY_COLOR, ec=ecol, lw=1.5),
                )
            self._pf_refresh_table()
            # Tự động load vị thế danh mục vào Exit Panel
            self._ep_load_positions(raw)

            # Nhúng vào self.cf (nằm trong scroll_frame — không có scroll riêng)
            self._fig = fig
            canvas = FigureCanvasTkAgg(fig, master=self.cf)
            canvas.draw()
            self._cw = canvas.get_tk_widget()
            self._cw.pack(fill="x", side="top")

            tbf      = tk.Frame(self.cf, bg=BG_CARD)
            tbf.pack(fill="x", side="top")
            self._tb = NavigationToolbar2Tk(canvas, tbf, pack_toolbar=False)
            self._tb.update()
            self._tb.pack(fill="x")

            # Scroll xuống để thấy biểu đồ
            self.after(150, lambda: self._master_canvas.yview_moveto(1.0))

            # Gửi Telegram
            if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
                # 1️⃣ Gửi bảng phiên gần nhất trước
                sessions_msg = generate_recent_sessions_message(
                    raw, hist, n=d.get("n_days", 10))
                gui_tin_nhan_telegram(sessions_msg)
                self._log(f"📊 Bảng {d.get('n_days', 10)} phiên đã gửi Telegram!")
                # 2️⃣ Gửi kế hoạch + ảnh biểu đồ
                img = f"chart_{raw}_temp.png"
                fig.savefig(img, bbox_inches="tight", dpi=150)
                gui_anh_telegram(msg, img)
                if os.path.exists(img):
                    try: os.remove(img)
                    except: pass
                self._log("📱 Kế hoạch + biểu đồ đã gửi về Telegram!")

            self.sv.set(
                f"✅  {raw}  |  HT: {ht:,.0f}  |  KC: {kc:,.0f}  |  Giá: {close:,.0f} VNĐ")
        except Exception as ex:
            self._log(f"[LỖI vẽ] {ex}")
            self.sv.set("⚠️  Lỗi vẽ biểu đồ.")

    def _clear_canvas(self):
        if self._cw:  self._cw.destroy();   self._cw = None
        if self._tb:  self._tb.destroy();   self._tb = None
        if self._fig: plt.close(self._fig); self._fig = None

    # ── LOG ───────────────────────────────────────────────────
    def _poll_log(self):
        try:
            while True: self._log(log_q.get_nowait())
        except queue.Empty: pass
        aid = self.after(100, self._poll_log)
        self._after_ids.append(aid)

    def _log(self, msg):
        self._log_lines.append(msg.strip())
        if len(self._log_lines) > 4: self._log_lines = self._log_lines[-4:]
        self.lv.set("  |  ".join(self._log_lines))

    # ── PORTFOLIO SYNC THREAD ─────────────────────────────────
    def _start_portfolio_sync(self):
        """Khởi động đồng bộ dữ liệu danh mục ngầm."""
        self.sv.set("🔄 Đang cập nhật dữ liệu danh mục...")
        threading.Thread(target=self._sync_portfolio_bg, daemon=True).start()

    def _sync_portfolio_bg(self):
        import yfinance as yf
        unique_tickers = list(set([p["ticker"] for p in self._portfolio.all]))
        if not unique_tickers:
            self.after(0, lambda: self.sv.set("⏸  Sẵn sàng. Nhập mã → Enter hoặc bấm Phân Tích."))
            return
            
        for raw in unique_tickers:
            try:
                ticker_sym = f"{raw}.VN" if not raw.endswith(".VN") else raw
                hist = yf.Ticker(ticker_sym).history(period="6mo")
                if hist.empty: continue
                close = hist['Close'].iloc[-1]
                sup, res, min_a, max_a = analyze_support_resistance(hist)
                ht = max([s for s in sup if s <= close], default=min_a)
                kc = min([r for r in res if r >= close], default=max_a)
                self._port_prices[raw] = (close, ht, kc)
                self._port_hist[raw] = hist
            except Exception as e:
                pass # skip
        self.after(0, self._pf_refresh_table)
        self.after(0, lambda: self.sv.set("✅ Đã cập nhật xong dữ liệu danh mục."))

    # ── TELEGRAM BOT THREAD ───────────────────────────────────
    def _start_bot_thread(self):
        """Khởi động Telegram bot ngầm trong daemon thread."""
        if not BOT_AVAILABLE or _bot_run is None:
            return
        self._bot_stop.clear()
        self._bot_thread = threading.Thread(
            target=_bot_run,
            args=(self._bot_stop,),
            daemon=True,
            name="TelegramBotThread"
        )
        self._bot_thread.start()

    # ── DESTROY ───────────────────────────────────────────────
    def destroy(self):
        # Dừng bot thread trước khi đóng cửa sổ
        self._bot_stop.set()
        for aid in self._after_ids:
            try: self.after_cancel(aid)
            except: pass
        self._after_ids.clear()
        self._clear_canvas()
        super().destroy()


if __name__ == "__main__":
    App().mainloop()
