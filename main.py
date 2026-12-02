"""
BrailleMath: rasm -> LaTeX (Gemini) -> Nemeth Brayl (MathCAT) -> .brf

Fayllar (hammasi bir papkada, masalan PythonProject):
    formula_ocr.py       shu fayl (asosiy dastur, 64-bit Python)
    braille_core.py      Brayl mantiqi
    braille_worker.py    MathCAT bilan ishlovchi 32-bit yordamchi
    braille_letters.json harflar jadvali (lug'at uchun)
    mathcat2\\           MathCAT qo'shimchasi ochilgan papka

O'rnatish (asosiy muhitga):
    pip install customtkinter pillow matplotlib google-genai keyring
O'rnatish (32-bit Python 3.11 ga):
    py -3.11-32 -m pip install latex2mathml
"""
import datetime
import io
import json
import os
import re
import threading
import time
import warnings
import tkinter as tk
from tkinter import filedialog

warnings.filterwarnings("ignore", category=UserWarning)

import customtkinter as ctk
from PIL import Image, ImageEnhance, ImageFilter, ImageGrab, ImageOps, ImageTk

import queue
import base64
import braille_core as bc
from logo_assets import LOGO_PNG_B64
import doc_pipeline as dp

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".formula_ocr.json")
KEYRING_SERVICE = "formula_ocr_gemini"
GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
ACCENT = "#2f7cf6"
ACCENT_HOVER = "#2468d6"
BG = ("#eef2f7", "#0b1220")
CARD = ("#ffffff", "#131c2e")
CARD2 = ("#f3f6fb", "#0f1728")
MUTED = ("gray40", "#8fa1ba")
EXAMPLES = [
    ("(a−b)² = a² − 2ab + b²", r"(a-b)^2 = a^2 - 2ab + b^2"),
    ("x + cos x − 1 = 0", r"x+\cos x-1=0"),
    ("Kasr 1/2", r"\frac{1}{2}"),
    ("Aniq integral", r"\int_0^1 x^2\,dx"),
    ("Kvadrat ildiz", r"\sqrt{x^2+1}"),
]
OK_COLOR = "#2ea043"
ERR_COLOR = "#f85149"
WARN_COLOR = "#d29922"

PROMPT = ("Transcribe ALL the content of this image, in the same order and with the same line breaks. "
          "Write plain text (titles, words, notes) exactly as written. "
          "Write every mathematical formula inside $...$ using standard LaTeX (\\cos, \\frac, \\int, ...). "
          "Do not solve or simplify anything. "
          "Output ONLY the transcribed content: no markdown fences, no explanation.")

HINT_IMAGE = ("Rasm shu yerda ko'rinadi\n\n"
              "Ctrl+O  fayl ochish      Ctrl+V  clipboard'dan\n\n"
              "Maslahat: Win+Shift+S bilan formulani qirqing")

# (yozuv, LaTeX, kursorni orqaga surish)
PALETTE = [
    ("a⁄b", r"\frac{}{}", 3), ("√", r"\sqrt{}", 1), ("xⁿ", "^{}", 1), ("xₙ", "_{}", 1),
    ("∑", r"\sum_{}^{}", 4), ("∫", r"\int_{}^{}", 4), ("lim", r"\lim_{}", 1), ("∞", r"\infty ", 0),
    ("π", r"\pi ", 0), ("α", r"\alpha ", 0), ("β", r"\beta ", 0), ("θ", r"\theta ", 0),
    ("≤", r"\le ", 0), ("≥", r"\ge ", 0), ("≠", r"\neq ", 0), ("±", r"\pm ", 0),
    ("×", r"\times ", 0), ("·", r"\cdot ", 0), ("→", r"\to ", 0), ("∂", r"\partial ", 0),
    ("∈", r"\in ", 0), ("∪", r"\cup ", 0), ("∩", r"\cap ", 0), ("∀", r"\forall ", 0),
    ("∃", r"\exists ", 0), ("sin", r"\sin ", 0), ("cos", r"\cos ", 0), ("tg", r"\tan ", 0),
    ("log", r"\log ", 0), ("ln", r"\ln ", 0),
]


# ============================================================ mavzular (ko'rinish)
PALETTES = {
    "kok": dict(mode="dark", ACCENT="#2f7cf6", ACCENT_HOVER="#2468d6", ON_ACCENT="white",
                BG=("#eef2f7", "#0b1220"), CARD=("#ffffff", "#131c2e"), CARD2=("#f3f6fb", "#0f1728"),
                CARD_WARM=("#ffffff", "#131c2e"), CARD_COOL=("#ffffff", "#131c2e"),
                MUTED=("gray40", "#8fa1ba"), TITLE=("gray10", "gray95"), BORDER="#243249",
                NAV_BG=("gray85", "#1d2a44"), NAV_HOVER=("gray75", "#2a3b5e"), NAV_TEXT=("gray10", "gray90"),
                IMG_BOX=("#f3f6fb", "#0f1728"),
                DOT_ON="#eaf2ff", DOT_OFF="#2a3850", DOT_HALO="#16233a", DOT_BG="#0f1728"),
    "yorug": dict(mode="light", ACCENT="#2f7cf6", ACCENT_HOVER="#2468d6", ON_ACCENT="white",
                  BG=("#eef2f7", "#eef2f7"), CARD=("#ffffff", "#ffffff"), CARD2=("#f3f6fb", "#f3f6fb"),
                  CARD_WARM=("#ffffff", "#ffffff"), CARD_COOL=("#ffffff", "#ffffff"),
                  MUTED=("gray40", "gray40"), TITLE=("gray10", "gray10"), BORDER="#d5dce6",
                  NAV_BG=("#e4e9f1", "#e4e9f1"), NAV_HOVER=("#d5dde9", "#d5dde9"), NAV_TEXT=("gray10", "gray10"),
                  IMG_BOX=("#f3f6fb", "#f3f6fb"),
                  DOT_ON="#111111", DOT_OFF="#d6d6d6", DOT_HALO="#ffffff", DOT_BG="#ffffff"),
    "oltin": dict(mode="dark", ACCENT="#d4af37", ACCENT_HOVER="#e8c254", ON_ACCENT="#0a0a0a",
                  BG=("#eef2f7", "#070707"), CARD=("#ffffff", "#121212"), CARD2=("#f3f3f3", "#1a1a1a"),
                  CARD_WARM=("#ffffff", "#1d1607"), CARD_COOL=("#ffffff", "#0e1116"),
                  MUTED=("gray40", "#c2a964"), TITLE=("#e8c254", "#e8c254"), BORDER="#9a7b22",
                  NAV_BG=("#e6e6e6", "#17120a"), NAV_HOVER=("#d9d9d9", "#2c2210"), NAV_TEXT=("#3b2e0a", "#f0cf6a"),
                  IMG_BOX=("#f6f0de", "#f6f0de"),
                  DOT_ON="#f7d04a", DOT_OFF="#b8891f", DOT_HALO="#4a3a12", DOT_BG="#0b0a07"),
}
PALETTE_LABELS = [("kok", "Ko'k (to'q, Windows uslubi)"),
                  ("yorug", "Yorug' (Windows uslubi)"),
                  ("oltin", "Oltin (qora va sariq)")]
_PALETTE_GLOBALS = ("ACCENT", "ACCENT_HOVER", "ON_ACCENT", "BG", "CARD", "CARD2", "CARD_WARM", "CARD_COOL",
                    "MUTED", "TITLE", "BORDER", "NAV_BG", "NAV_HOVER", "NAV_TEXT", "IMG_BOX",
                    "DOT_ON", "DOT_OFF", "DOT_HALO", "DOT_BG")


def apply_palette(name):
    """Tanlangan mavzu ranglarini modul o'zgaruvchilariga qo'yadi. Rejim (dark/light) ni qaytaradi."""
    p = PALETTES.get(name, PALETTES["kok"])
    g = globals()
    for key in _PALETTE_GLOBALS:
        g[key] = p[key]
    return p["mode"]


HISTORY_PATH = os.path.join(os.path.expanduser("~"), ".formula_ocr_tarix.json")


def load_history():
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def add_history(entry):
    data = load_history()
    data.insert(0, entry)
    try:
        with open(HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(data[:200], f, ensure_ascii=False, indent=2)
    except Exception:
        pass


class HistoryPanel(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=CARD, corner_radius=14)
        self.app = app
        ctk.CTkLabel(self, text="Saqlangan natijalar (eng yangisi birinchi)",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=16, pady=(14, 6))
        box = ctk.CTkScrollableFrame(self)
        box.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        items = load_history()
        if not items:
            ctk.CTkLabel(box, text="Hali natija saqlanmagan", text_color=MUTED).pack(pady=20)
        for e in items:
            row = ctk.CTkFrame(box, corner_radius=10, fg_color=CARD2)
            row.pack(fill="x", padx=4, pady=4)
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            ctk.CTkLabel(left, text=e.get("vaqt", ""), text_color=MUTED, anchor="w",
                         font=ctk.CTkFont(size=11)).pack(anchor="w")
            latex = e.get("latex", "")
            short = latex[:90] + ("..." if len(latex) > 90 else "")
            ctk.CTkLabel(left, text=short, anchor="w", font=ctk.CTkFont(family="Consolas", size=13)).pack(anchor="w")
            ctk.CTkButton(row, text="Ochish", width=90, height=30, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                          text_color=ON_ACCENT,
                          command=lambda x=latex: self._open(x)).pack(side="right", padx=12)

    def _open(self, latex):
        self.app.text.delete("1.0", "end")
        # Eski tarix yozuvlari $ belgisisiz saqlangan bo'lishi mumkin.
        self.app.text.insert("1.0", wrap_math(latex))
        self.app._pipeline()
        self.app.show_main()



# ============================================================ sozlamalar va kalit
def load_config(path=CONFIG_PATH):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg, path=CONFIG_PATH):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def valid_key(key):
    return bool(re.fullmatch(r"[A-Za-z0-9._\-]{20,200}", key or ""))


def load_key(cfg):
    try:
        import keyring
        k = keyring.get_password(KEYRING_SERVICE, "gemini")
        if k:
            return k
    except Exception:
        pass
    return cfg.get("api_key") or os.environ.get("GEMINI_API_KEY", "")


def save_key(key, cfg, path=CONFIG_PATH):
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, "gemini", key)
        cfg.pop("api_key", None)
        save_config(cfg, path)
        return "keyring"
    except Exception:
        cfg["api_key"] = key
        save_config(cfg, path)
        return "file"


def delete_key(cfg, path=CONFIG_PATH):
    try:
        import keyring
        keyring.delete_password(KEYRING_SERVICE, "gemini")
    except Exception:
        pass
    cfg.pop("api_key", None)
    save_config(cfg, path)


# ============================================================ OCR (Gemini)
def clean_latex(text):
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0]
    t = t.strip()
    for a, b in (("$$", "$$"), ("\\[", "\\]"), ("$", "$")):
        if t.startswith(a) and t.endswith(b) and len(t) >= len(a) + len(b):
            t = t[len(a):len(t) - len(b)].strip()
            break
    return t


def error_kind(e):
    low = str(e).lower()
    if any(x in low for x in ("503", "unavailable", "overloaded", "high demand", "timeout", "deadline")):
        return "retry"
    if any(x in low for x in ("429", "quota", "resource_exhausted", "404", "is not found")):
        return "next"
    return "fatal"


def latex_diffs(a, b, limit=10):
    """Ikki LaTeX o'rtasidagi farqli joylarni (asl, ikkinchi) juftliklari ko'rinishida qaytaradi."""
    import difflib
    sa = re.sub(r"\s+", "", normalize_latex(a or ""))
    sb = re.sub(r"\s+", "", normalize_latex(b or ""))
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, sa, sb, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append((sa[i1:i2] or "\u2205", sb[j1:j2] or "\u2205"))
            if len(out) >= limit:
                break
    return out


def recognize(img, api_key, model, on_retry=None):
    from google import genai
    img = img.convert("RGB")
    img.thumbnail((2000, 2000))
    client = genai.Client(api_key=api_key)
    order = [model] + [m for m in GEMINI_MODELS if m != model]
    last = None
    for m in order:
        for attempt in range(3):
            try:
                chat = client.chats.create(model=m)
                resp = chat.send_message([img, PROMPT])
                latex = clean_latex(resp.text)
                if not latex:
                    raise RuntimeError("Model bo'sh javob qaytardi. Rasmni formulaga qirqib qayta urining.")
                return latex, m
            except Exception as e:  # noqa
                last = e
                kind = error_kind(e)
                if kind == "fatal":
                    raise
                if kind == "next":
                    break
                if on_retry:
                    on_retry(m, attempt + 1)
                if attempt < 2:
                    time.sleep(3 * (attempt + 1))
    raise last


def explain_error(e):
    m = str(e)
    low = m.lower()
    if "api key not valid" in low or "api_key_invalid" in low or "illegal header" in low:
        return "API kaliti noto'g'ri yoki to'liq emas. Sozlamalarda qayta kiriting."
    if "503" in m or "unavailable" in low or "high demand" in low:
        return "Google serveri hozir band (503). Bir-ikki daqiqadan keyin qayta urining."
    if "429" in m or "quota" in low or "resource_exhausted" in low:
        return "Bepul limit vaqtincha tugadi. Birozdan keyin urining yoki boshqa model tanlang."
    if "404" in m or "is not found" in low:
        return "Model topilmadi. Sozlamalarda boshqa modelni tanlang."
    if "403" in m or "permission" in low or "location" in low:
        return "Ruxsat yo'q yoki bu hududda xizmat ishlamaydi."
    if "connect" in low or "timeout" in low or "resolve" in low or "network" in low:
        return "Internetga ulanib bo'lmadi. Ulanishni tekshiring."
    return m[:300]


# ============================================================ rasm va formula
def preprocess(img, scale=1.0, contrast=1.0, sharpen=0.0, binarize=False, threshold=128):
    img = img.convert("L")
    if scale != 1.0:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
    img = ImageOps.autocontrast(img)
    if contrast != 1.0:
        img = ImageEnhance.Contrast(img).enhance(contrast)
    if sharpen > 0:
        img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=int(sharpen * 100), threshold=3))
    if binarize:
        t = int(threshold)
        img = img.point(lambda p: 255 if p > t else 0)
    return img.convert("RGB")


def render_latex(latex):
    """LaTeX'ni rasmga aylantiradi (faqat tekshirish uchun)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    expr = latex.strip().strip("$")
    # matplotlib mathtext faqat \leq va \geq ni tanaydi; Gemini esa \le, \ge qaytarishi mumkin
    expr = re.sub(r"\\le(?![a-zA-Z])", r"\\leq", expr)
    expr = re.sub(r"\\ge(?![a-zA-Z])", r"\\geq", expr)
    fig = plt.figure(figsize=(0.01, 0.01))
    fig.text(0, 0, f"${expr}$", fontsize=26, color="black")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", pad_inches=0.15, facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def _mathtext_line(seg):
    """\\text{X} qismlarini oddiy matnga, qolganini matematikaga aylantiradi."""
    seg = seg.replace("\\le ", "\\leq ").replace("\\ge ", "\\geq ")
    out = ""
    for i, piece in enumerate(re.split(r"\\text\{([^}]*)\}", seg)):
        if i % 2:
            out += piece
        elif piece.strip():
            out += "$" + piece.strip() + "$"
    return out


def render_preview(parts):
    """Matn va formulani satrma-satr chizadi: sarlavha, matn va formulalar bir rasmda."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    lines = [""]
    for is_math, c in parts:
        if is_math:
            for k, seg in enumerate(re.split(r"\\\\", c)):
                if k:
                    lines.append("")
                lines[-1] += " " + _mathtext_line(seg)
        else:
            for k, seg in enumerate(c.split("\n")):
                if k:
                    lines.append("")
                lines[-1] += seg
    lines = [l.strip() for l in lines if l.strip()] or [" "]
    fig = plt.figure(figsize=(6, 0.7 * len(lines) + 0.4))
    for i, line in enumerate(lines):
        y = 1 - (i + 0.6) / (len(lines) + 0.2)
        try:
            fig.text(0.03, y, line, fontsize=22, color="black", va="center")
        except Exception:
            # matematika xato bo'lsa, $ belgilarisiz oddiy matn
            fig.text(0.03, y, line.replace("$", ""), fontsize=18, color="black", va="center")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", pad_inches=0.2, facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def normalize_latex(s):
    s = (s or "").strip()
    s = s.strip("$").strip()
    s = s.replace("\\displaystyle", "").replace("\\left", "").replace("\\right", "")
    return re.sub(r"\s+", " ", s).strip()


_MATH_SPLIT = re.compile(r"(\$\$.+?\$\$|\$.+?\$)", re.S)


def wrap_math(latex):
    """Agar natijada $ belgilari bo'lsa, o'zgartirmaydi (matn + formulalar aralash).
    $ belgisi yo'q bo'lsa, butun natijani formula sifatida $...$ ichiga o'raydi."""
    s = (latex or "").strip()
    if "$" in s:
        return s
    return f"${s}$" if s else ""


def split_parts(raw):
    """Matnni [(is_math, qism), ...] ro'yxatiga bo'ladi. Formulalar $...$ ichida."""
    parts = []
    for chunk in _MATH_SPLIT.split(raw or ""):
        if not chunk:
            continue
        if chunk.startswith("$"):
            inner = normalize_latex(chunk)
            if inner:
                parts.append((True, inner))
        else:
            parts.append((False, chunk))
    return parts


def draw_cells(canvas, lines, cell_w=26, line_gap=16, pad=10, fit=False):
    """Brayl katakchalarini nuqtalar ko'rinishida chizadi (2x3 nuqta)."""
    cell_h = cell_w * 1.6
    r = max(1.6, cell_w * 0.115)
    canvas.delete("all")
    maxlen = max([len(ln) for ln in lines] + [1])
    width = pad * 2 + maxlen * cell_w
    height = pad * 2 + len(lines) * cell_h + max(0, len(lines) - 1) * line_gap
    for li, line in enumerate(lines):
        y0 = pad + li * (cell_h + line_gap)
        for ci, ch in enumerate(line):
            x0 = pad + ci * cell_w
            on = set(bc.dots_of(ch))
            for d in range(1, 7):
                col = 0 if d <= 3 else 1
                row = (d - 1) % 3
                cx = x0 + cell_w * (0.32 + 0.36 * col)
                cy = y0 + cell_h * (0.18 + 0.32 * row)
                if d in on:
                    hr = r * 2.1
                    canvas.create_oval(cx - hr, cy - hr, cx + hr, cy + hr, fill=DOT_HALO, outline=DOT_HALO)
                    canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=DOT_ON, outline=DOT_ON)
                else:
                    rr = r * 0.45
                    canvas.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill=DOT_OFF, outline=DOT_OFF)
    if fit:
        canvas.configure(width=int(width), height=int(height))
    canvas.configure(scrollregion=(0, 0, width, height))
    return width, height


# ============================================================ sozlamalar oynasi
class SettingsPanel(ctk.CTkFrame):
    TABS = ("Gemini", "Brayl", "Rasm", "Lug'at", "Ko'rinish", "Haqida")

    def __init__(self, parent, app, tab="Gemini"):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.tv = ctk.CTkTabview(self)
        self.tv.pack(fill="both", expand=True, padx=12, pady=12)
        for t in self.TABS:
            self.tv.add(t)
        self._build_gemini(self.tv.tab("Gemini"))
        self._build_braille(self.tv.tab("Brayl"))
        self._build_image(self.tv.tab("Rasm"))
        self._build_dict(self.tv.tab("Lug'at"))
        self._build_look(self.tv.tab("Ko'rinish"))
        self._build_about(self.tv.tab("Haqida"))
        self.tv.set(tab)

    # ---- Gemini
    def _build_gemini(self, tab):
        bold = ctk.CTkFont(weight="bold")
        ctk.CTkLabel(tab, text="Gemini API kaliti", font=bold, anchor="w").pack(fill="x", padx=12, pady=(12, 4))
        self.key_entry = ctk.CTkEntry(tab, show="•", height=36, placeholder_text="Kalitni shu yerga qo'ying")
        self.key_entry.pack(fill="x", padx=12)
        if self.app.api_key:
            self.key_entry.insert(0, self.app.api_key)
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(8, 0))
        self.show_key = ctk.CTkCheckBox(row, text="Ko'rsatish", command=self._toggle_key)
        self.show_key.pack(side="left")
        self.remember = ctk.CTkCheckBox(row, text="Kalitni eslab qolish (Windows xavfsiz ombori)")
        if self.app.cfg.get("remember", True):
            self.remember.select()
        self.remember.pack(side="left", padx=20)
        btns = ctk.CTkFrame(tab, fg_color="transparent")
        btns.pack(fill="x", padx=12, pady=(14, 0))
        ctk.CTkButton(btns, text="Saqlash", width=120, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=self._save_key).pack(side="left")
        ctk.CTkButton(btns, text="Kalitni o'chirish", width=140, fg_color="transparent", border_width=1,
                      text_color=("gray20", "gray80"), command=self._forget_key).pack(side="left", padx=10)
        self.key_state = ctk.CTkLabel(tab, text="", anchor="w", text_color="gray55")
        self.key_state.pack(fill="x", padx=12, pady=(10, 0))
        if self.app.api_key:
            self.key_state.configure(text="✓ Kalit kiritilgan", text_color=OK_COLOR)
        ctk.CTkLabel(tab, text="Kalit olish: aistudio.google.com/apikey (nusxalash belgisini bosing).\n"
                               "Kalitni hech kimga yubormang.", anchor="w", justify="left",
                     text_color="gray55").pack(fill="x", padx=12, pady=(6, 0))
        ctk.CTkLabel(tab, text="Model", font=bold, anchor="w").pack(fill="x", padx=12, pady=(20, 4))
        self.model_menu = ctk.CTkOptionMenu(tab, values=GEMINI_MODELS, command=self._model_changed, width=260)
        m = self.app.cfg.get("model")
        self.model_menu.set(m if m in GEMINI_MODELS else GEMINI_MODELS[0])
        self.model_menu.pack(anchor="w", padx=12)

    def _toggle_key(self):
        self.key_entry.configure(show="" if self.show_key.get() else "•")

    def _save_key(self):
        ok, msg = self.app.set_api_key(self.key_entry.get(), bool(self.remember.get()))
        self.key_state.configure(text=("✓ " if ok else "✗ ") + msg, text_color=OK_COLOR if ok else ERR_COLOR)

    def _forget_key(self):
        delete_key(self.app.cfg)
        self.app.api_key = ""
        self.key_entry.delete(0, "end")
        self.key_state.configure(text="Kalit o'chirildi", text_color="gray55")

    def _model_changed(self, value):
        self.app.cfg["model"] = value
        save_config(self.app.cfg)

    # ---- Brayl
    def _build_braille(self, tab):
        bold = ctk.CTkFont(weight="bold")
        ctk.CTkLabel(tab, text="Brayl dvigateli (MathCAT, Nemeth)", font=bold, anchor="w"
                     ).pack(fill="x", padx=12, pady=(12, 4))
        self.eng_state = ctk.CTkLabel(tab, text=self.app.engine.message, anchor="w", justify="left",
                                      wraplength=780)
        self.eng_state.pack(fill="x", padx=12)
        self.eng_paths = ctk.CTkLabel(tab, text="", anchor="w", justify="left", text_color="gray55",
                                      wraplength=780)
        self.eng_paths.pack(fill="x", padx=12, pady=(4, 0))
        self._update_paths()
        ctk.CTkButton(tab, text="Qayta tekshirish", width=160, command=self._recheck).pack(anchor="w", padx=12,
                                                                                         pady=(10, 0))
        ctk.CTkLabel(tab, text="Sahifa o'lchami (printer uchun)", font=bold, anchor="w"
                     ).pack(fill="x", padx=12, pady=(24, 4))
        self.cells_lbl = self._slider(tab, "Bir qatordagi katak soni", 20, 60, self.app.cells, self._cells_changed)
        self.lines_lbl = self._slider(tab, "Bir sahifadagi qator soni", 10, 40, self.app.lpp, self._lines_changed)
        ctk.CTkLabel(tab, text="Qiymatlar printeringiz qog'ozi va sozlamasiga bog'liq. Odatda 40 katak va 25 qator.",
                     anchor="w", text_color="gray55", wraplength=780, justify="left"
                     ).pack(fill="x", padx=12, pady=(6, 0))
        ctk.CTkLabel(tab, text="Nuqtalar o'lchami", font=bold, anchor="w").pack(fill="x", padx=12, pady=(18, 4))
        self.size_menu = ctk.CTkOptionMenu(tab, values=["Kichik", "O'rtacha", "Katta"], width=160,
                                           command=self._size_changed)
        self.size_menu.set({18: "Kichik", 26: "O'rtacha", 36: "Katta"}.get(self.app.dot_size, "O'rtacha"))
        self.size_menu.pack(anchor="w", padx=12)

    def _slider(self, tab, label, lo, hi, value, command):
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(4, 0))
        ctk.CTkLabel(row, text=label, width=220, anchor="w").pack(side="left")
        val = ctk.CTkLabel(row, text=str(int(value)), width=40)
        s = ctk.CTkSlider(row, from_=lo, to=hi, number_of_steps=hi - lo, width=300,
                          command=lambda v: command(int(round(v)), val))
        s.set(value)
        s.pack(side="left", padx=8)
        val.pack(side="left")
        return val

    def _cells_changed(self, v, lbl):
        lbl.configure(text=str(v))
        self.app.cells = v
        self.app.cfg["cells_per_line"] = v
        save_config(self.app.cfg)
        self.app.schedule_relayout()

    def _lines_changed(self, v, lbl):
        lbl.configure(text=str(v))
        self.app.lpp = v
        self.app.cfg["lines_per_page"] = v
        save_config(self.app.cfg)
        self.app.schedule_relayout()

    def _size_changed(self, value):
        self.app.dot_size = {"Kichik": 18, "O'rtacha": 26, "Katta": 36}[value]
        self.app.cfg["dot_size"] = self.app.dot_size
        save_config(self.app.cfg)
        self.app.schedule_relayout()

    def _update_paths(self):
        e = self.app.engine
        txt = ""
        if e.cmd:
            txt += "Python: " + " ".join(e.cmd) + "\n"
        if e.mathcat_dir:
            txt += "MathCAT: " + e.mathcat_dir
        self.eng_paths.configure(text=txt)

    def _recheck(self):
        self.eng_state.configure(text="Tekshirilmoqda...", text_color="gray55")

        def work():
            ok, msg = self.app.engine.detect()
            self.after(0, self._recheck_done, ok, msg)

        threading.Thread(target=work, daemon=True).start()

    def _recheck_done(self, ok, msg):
        self.eng_state.configure(text=("✓ " if ok else "✗ ") + msg, text_color=OK_COLOR if ok else ERR_COLOR)
        self._update_paths()
        self.app._engine_label()

    # ---- Rasm
    def _build_image(self, tab):
        tab = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        tab.pack(fill="both", expand=True)
        ctk.CTkLabel(tab, text="Rasmni yaxshilash", font=ctk.CTkFont(weight="bold"), anchor="w"
                     ).pack(fill="x", padx=12, pady=(12, 4))
        ctk.CTkLabel(tab, text="Odatda kerak emas: Gemini asl rasmni yaxshi o'qiydi. Rasm xira yoki juda mayda\n"
                               "bo'lsa yoqing. Yaxshilash faqat Gemini'ga yuborishda ishlatiladi.",
                     anchor="w", justify="left", text_color="gray55").pack(fill="x", padx=12)
        self.sw_enh = ctk.CTkSwitch(tab, text="Rasmni yaxshilashni yoqish", command=self._img_changed)
        if self.app.cfg.get("enhance"):
            self.sw_enh.select()
        self.sw_enh.pack(anchor="w", padx=12, pady=(14, 0))
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(10, 0))
        ctk.CTkLabel(row, text="Kattalashtirish", width=140, anchor="w").pack(side="left")
        self.scale_menu = ctk.CTkOptionMenu(row, values=["1x", "2x", "3x"], width=100,
                                            command=lambda v: self._img_changed())
        self.scale_menu.set(f"{int(self.app.cfg.get('scale', 2))}x")
        self.scale_menu.pack(side="left")
        self._img_slider(tab, "Kontrast", 0.5, 2.0, 15, float(self.app.cfg.get("contrast", 1.3)), "contrast", 1)
        self._img_slider(tab, "Tiniqlashtirish", 0.0, 2.0, 20, float(self.app.cfg.get("sharpen", 1.0)), "sharpen", 1)
        self.sw_bin = ctk.CTkSwitch(tab, text="Binarizatsiya (oq-qora ajratish)", command=self._img_changed)
        if self.app.cfg.get("binarize"):
            self.sw_bin.select()
        self.sw_bin.pack(anchor="w", padx=12, pady=(16, 0))
        self._img_slider(tab, "Chegara (0–255)", 60, 200, 140, int(self.app.cfg.get("threshold", 128)),
                         "threshold", 0)
        ctk.CTkLabel(tab, text="Yaxshilash yoqilgan bo'lsagina ishlaydi. Binarizatsiya faqat qora-oq chizmali "
                               "formulalarda foydali, aks holda rasmni yomonlashtirishi mumkin.",
                     anchor="w", justify="left", text_color="gray55", wraplength=640
                     ).pack(fill="x", padx=12, pady=(10, 0))

    def _img_slider(self, parent, label, lo, hi, steps, value, key, digits):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(8, 0))
        ctk.CTkLabel(row, text=label, width=160, anchor="w").pack(side="left")
        val = ctk.CTkLabel(row, text=f"{value:.{digits}f}", width=50)
        s = ctk.CTkSlider(row, from_=lo, to=hi, number_of_steps=steps, width=300,
                          command=lambda v: self._slider_moved(key, v, val, digits))
        s.set(value)
        s.pack(side="left", padx=8)
        val.pack(side="left")
        return s

    def _slider_moved(self, key, v, lbl, digits):
        v = round(float(v), digits) if digits else int(round(float(v)))
        lbl.configure(text=f"{v:.{digits}f}")
        self.app.cfg[key] = v
        save_config(self.app.cfg)

    def _img_changed(self):
        self.app.cfg["enhance"] = bool(self.sw_enh.get())
        self.app.cfg["scale"] = float(self.scale_menu.get().rstrip("x"))
        self.app.cfg["binarize"] = bool(self.sw_bin.get())
        save_config(self.app.cfg)

    # ---- Lug'at
    def _build_dict(self, tab):
        top = ctk.CTkFrame(tab, fg_color="transparent")
        top.pack(fill="x", padx=8, pady=(8, 4))
        self.cat_menu = ctk.CTkOptionMenu(top, values=bc.dictionary_categories(), width=240,
                                          command=lambda v: self._fill())
        self.cat_menu.pack(side="left")
        self.search = ctk.CTkEntry(top, placeholder_text="Qidirish (belgi, LaTeX yoki nom)", width=300)
        self.search.pack(side="left", padx=10)
        self.search.bind("<KeyRelease>", lambda e: self._fill())
        self.dict_note = ctk.CTkLabel(tab, text="", anchor="w", justify="left", wraplength=800,
                                      text_color="gray55")
        self.dict_note.pack(fill="x", padx=10)
        self.rows = ctk.CTkScrollableFrame(tab)
        self.rows.pack(fill="both", expand=True, padx=8, pady=8)
        self._load_dict()

    def _load_dict(self):
        if self.app.dict_cache:
            self._fill()
            return
        self.dict_note.configure(text="Matematik belgilar yuklanmoqda...", text_color="gray55")

        def work():
            items = [x[2] for x in bc.math_dictionary()]
            try:
                res = self.app.engine.convert(items)
                cache = dict(zip(items, res))
                err = None
            except Exception as e:  # noqa
                cache, err = {}, str(e)
            self.after(0, self._dict_loaded, cache, err)

        threading.Thread(target=work, daemon=True).start()

    def _dict_loaded(self, cache, err):
        if err:
            self.dict_note.configure(text="Matematik belgilarni olib bo'lmadi: " + err, text_color=ERR_COLOR)
        else:
            self.app.dict_cache = cache
            self.dict_note.configure(
                text="Matematik belgilar Nemeth kodi (xalqaro) bo'yicha dasturning o'zidan olinadi, "
                     "shuning uchun natija bilan doim bir xil. O'zbek harflari Gemini ma'lumoti, "
                     "mutaxassis tasdiqlamagan.", text_color="gray55")
        self._fill()

    def _items(self):
        q = self.search.get().strip().lower()
        cat = self.cat_menu.get()
        letters_cat = bc.dictionary_categories()[-1]
        out = []
        if q or cat != letters_cat:
            for c, name, latex in bc.math_dictionary():
                if not q and c != cat:
                    continue
                if q and q not in name.lower() and q not in latex.lower():
                    continue
                r = self.app.dict_cache.get(latex)
                uni, status, color = None, "", "gray55"
                if r is None:
                    status = "yuklanmoqda..."
                elif r.get("ok"):
                    uni = r["braille"]
                else:
                    status, color = "xato: " + r.get("error", "?")[:80], ERR_COLOR
                out.append({"name": name, "sub": latex, "uni": uni, "status": status, "color": color})
        if q or cat == letters_cat:
            colors = {"xalqaro": OK_COLOR, "tekshirilmagan": WARN_COLOR, "ZIDDIYATLI": ERR_COLOR}
            for e in bc.load_letters():
                hay = (e.get("harf", "") + " " + e.get("izoh", "") + " " + e.get("yozuv", "")).lower()
                if q and q not in hay:
                    continue
                uni = e.get("unicode") or "   ".join(e.get("nomzodlar", []))
                status = e.get("holat", "")
                if e.get("izoh") and status != "xalqaro":
                    status += ": " + e["izoh"]
                out.append({"name": f"{e.get('harf', '')}   ({e.get('yozuv', '')})", "sub": "harf",
                            "uni": uni, "status": status, "color": colors.get(e.get("holat"), "gray55")})
        return out

    def _fill(self):
        for w in self.rows.winfo_children():
            w.destroy()
        items = self._items()
        if not items:
            ctk.CTkLabel(self.rows, text="Hech narsa topilmadi", text_color="gray55").pack(pady=20)
            return
        for it in items[:150]:
            self._row(it)
        if len(items) > 150:
            ctk.CTkLabel(self.rows, text=f"... yana {len(items) - 150} ta (qidiruvni aniqlashtiring)",
                         text_color="gray55").pack(pady=8)

    def _row(self, it):
        row = ctk.CTkFrame(self.rows, fg_color=("gray88", "gray20"), corner_radius=8)
        row.pack(fill="x", pady=3, padx=2)
        row.grid_columnconfigure(0, weight=1)
        left = ctk.CTkFrame(row, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=10, pady=6)
        ctk.CTkLabel(left, text=it["name"], anchor="w", font=ctk.CTkFont(size=14, weight="bold")
                     ).pack(anchor="w")
        ctk.CTkLabel(left, text=it["sub"], anchor="w", text_color="gray55",
                     font=ctk.CTkFont(family="Consolas", size=12)).pack(anchor="w")
        if it.get("status"):
            ctk.CTkLabel(left, text=it["status"], anchor="w", text_color=it.get("color", "gray55"),
                         font=ctk.CTkFont(size=11), wraplength=340, justify="left").pack(anchor="w")
        uni = it.get("uni")
        if uni:
            ctk.CTkLabel(row, text=uni, font=ctk.CTkFont(family="Segoe UI Symbol", size=22)
                         ).grid(row=0, column=1, padx=10)
            lines, _w = bc.wrap_cells(uni, 18)
            cv = tk.Canvas(row, bg="white", highlightthickness=0, width=10, height=10)
            draw_cells(cv, lines, cell_w=15, line_gap=6, pad=5, fit=True)
            cv.grid(row=0, column=2, padx=10, pady=6)

    # ---- Haqida
    def _build_look(self, tab):
        ctk.CTkLabel(tab, text="Mavzu (ranglar sxemasi)", font=ctk.CTkFont(weight="bold"),
                     anchor="w").pack(fill="x", padx=12, pady=(12, 4))
        self.palette_var = ctk.StringVar(value=self.app.cfg.get("palette", "kok"))
        for key, text in PALETTE_LABELS:
            ctk.CTkRadioButton(tab, text=text, variable=self.palette_var, value=key,
                               command=self._palette_changed).pack(anchor="w", padx=16, pady=6)
        self.look_note = ctk.CTkLabel(tab, text="Mavzu dasturni qayta ochganingizda qo'llanadi.",
                                      text_color="gray55", anchor="w")
        self.look_note.pack(fill="x", padx=12, pady=(14, 4))

    def _palette_changed(self):
        self.app.cfg["palette"] = self.palette_var.get()
        save_config(self.app.cfg)
        self.look_note.configure(text="Saqlandi. Yangi mavzu dasturni qayta ochganingizda qo'llanadi.",
                                 text_color=OK_COLOR)

    def _build_about(self, tab):
        box = ctk.CTkTextbox(tab, wrap="word")
        box.pack(fill="both", expand=True, padx=8, pady=8)
        box.insert("1.0",
                   "BrailleMath\n\n"
                   "Oqim: rasm → LaTeX (Gemini) → Brayl (MathCAT, Nemeth kodi) → .brf fayl.\n\n"
                   "MUHIM:\n"
                   "• Brayl matematikasi uchun xalqaro Nemeth kodi ishlatiladi. Bu O'zbekistonning rasmiy "
                   "standarti emas. Muhim natijalarni Brayl bilimdoni tekshirishi tavsiya etiladi.\n"
                   "• Gemini formulani adashib o'qishi mumkin. Har doim 2-bo'limdagi asl rasm bilan solishtiring.\n"
                   "• Avtomatik tekshiruv shubhali belgilarni ko'rsatadi. Shubhali natija ham saqlanadi, "
                   "lekin 'tekshiruvdan o'tmagan' deb belgilanadi.\n"
                   "• Nemeth'ning qator bo'lish qoidalari hali to'liq qo'llanmaydi: uzun formulalar "
                   "bo'sh joylarda bo'linadi.\n"
                   "• O'zbek harflari jadvali Gemini ma'lumoti va tasdiqlanmagan; g' va ғ harflari ziddiyatli.\n\n"
                   "Saqlanadigan fayllar: .brf (printer), .txt (Brayl belgilari), .tex (LaTeX), "
                   "_rasm.png (asl rasm), .json (ma'lumot va tasdiqlovchi ismi).\n")
        box.configure(state="disabled")


# ============================================================ asosiy oyna
class PdfPanel(ctk.CTkFrame):
    """PDF kitobni Brayl (.brf) fayliga o'girish paneli. Asosiy maydon o'rnida ochiladi."""

    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.src = ""
        self.out_dir = ""
        self.running = False
        self.q = queue.Queue()
        self._build()
        self.after(150, self._poll)

    def _build(self):
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        card.pack(fill="both", expand=True, padx=14, pady=14)
        ctk.CTkLabel(card, text="Kitobni Brayl formatiga o'girish",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=16, pady=(14, 6))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16)
        self.src_lbl = ctk.CTkLabel(row, text="Fayl tanlanmagan", anchor="w", text_color=MUTED)
        self.src_lbl.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(row, text="PDF tanlash", width=130, command=self._pick).pack(side="right")
        self.bar = ctk.CTkProgressBar(card, height=14)
        self.bar.set(0)
        self.bar.pack(fill="x", padx=16, pady=(18, 4))
        self.pct = ctk.CTkLabel(card, text="0%", anchor="w")
        self.pct.pack(fill="x", padx=16)
        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=8)
        self.btn_start = ctk.CTkButton(btns, text="Boshlash", width=160, fg_color=ACCENT,
                                       hover_color=ACCENT_HOVER, command=self._start)
        self.btn_start.pack(side="left")
        self.btn_open = ctk.CTkButton(btns, text="Natija papkasini ochish", width=200,
                                      state="disabled", command=self._open_out)
        self.btn_open.pack(side="left", padx=8)
        self.log = ctk.CTkTextbox(card, height=260)
        self.log.pack(fill="both", expand=True, padx=16, pady=(4, 16))
        self._log("Tayyor. PDF tanlang va 'Boshlash' ni bosing.")

    def _log(self, text):
        self.log.insert("end", str(text).rstrip() + "\n")
        self.log.see("end")

    def _pick(self):
        path = filedialog.askopenfilename(
            parent=self, title="Kitob faylini tanlang",
            filetypes=[("PDF yoki rasm", "*.pdf *.png *.jpg *.jpeg"), ("Hammasi", "*.*")])
        if not path:
            return
        self.src = path
        self.out_dir = os.path.join(os.path.dirname(path), "natija")
        self.src_lbl.configure(text=os.path.basename(path), text_color=("gray10", "gray90"))
        self._log(f"Tanlandi: {path}")

    def _start(self):
        if self.running:
            return
        if not self.src:
            self._log("Avval PDF faylni tanlang.")
            return
        if not self.app.api_key:
            self._log("Gemini API kaliti kerak: Sozlamalar \u2192 Gemini.")
            return
        self.running = True
        self.btn_start.configure(state="disabled")
        self.btn_open.configure(state="disabled")
        self.bar.set(0)
        self.pct.configure(text="Boshlanmoqda...")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            base = os.path.splitext(os.path.basename(self.src))[0]
            os.makedirs(self.out_dir, exist_ok=True)
            out = os.path.join(self.out_dir, base + ".brf")
            engine = self.app.engine if self.app.engine.ok else None
            if engine is None:
                self.q.put(("log", "Ogohlantirish: Brayl dvigateli topilmadi, formulalar belgilanmaydi."))
            res = dp.convert_file(
                self.src, out, self.app.api_key, engine=engine,
                on_progress=lambda d, t, m: self.q.put(("prog", d, t, m)))
            self.q.put(("done", res, None))
        except Exception as e:  # noqa
            self.q.put(("done", None, e))

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "log":
                    self._log(item[1])
                elif item[0] == "prog":
                    _, d, t, m = item
                    frac = d / t if t else 1.0
                    self.bar.set(frac)
                    self.pct.configure(text=f"{100 * frac:.0f}%   {m}")
                elif item[0] == "done":
                    self._finish(item[1], item[2])
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self.after(150, self._poll)
        except Exception:  # noqa
            pass

    def _finish(self, res, err):
        self.running = False
        self.btn_start.configure(state="normal")
        if err is not None:
            self.pct.configure(text="Xato")
            self._log("Xato: " + str(err))
            return
        self.bar.set(1)
        self.pct.configure(text=f"Tayyor: {res.pages_ok}/{res.pages_total} sahifa")
        self._log(res.report())
        self._log(f"Fayllar saqlandi: {self.out_dir}")
        self.btn_open.configure(state="normal")

    def _open_out(self):
        try:
            os.startfile(self.out_dir)
        except Exception as e:  # noqa
            self._log(f"Papkani ochib bo'lmadi: {e}")


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        mode = apply_palette(self.cfg.get("palette", "kok"))
        ctk.set_appearance_mode(mode)
        ctk.set_default_color_theme("blue")
        self.title("BrailleMath")
        self.geometry("1360x880")
        self.minsize(1180, 760)
        self.configure(fg_color=BG)

        self.engine = bc.BrailleEngine(self.cfg)
        self.api_key = load_key(self.cfg)
        self.cells = int(self.cfg.get("cells_per_line", 40))
        self.lpp = int(self.cfg.get("lines_per_page", 25))
        self.dot_size = int(self.cfg.get("dot_size", 26))
        self.dict_cache = {}

        self.original = None
        self.src_name = ""
        self._render_pil = None
        self._img_c = self._render_c = None
        self.braille = ""
        self.braille_lines = []
        self.braille_warns = []
        self.braille_error = ""
        self._seq = 0
        self._jobs = {}
        self._toast = None
        self._settings = None
        self.pdf_panel = None
        self.main_frame = None
        self._panels = {}

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)
        self._build_sidebar()
        self._build_topbar()
        self._build_body()
        self._bind_keys()
        self.after(400, self._check_engine)
        if not self.api_key:
            self.after(1000, lambda: self.toast("Gemini API kaliti kerak: \u2699 Sozlamalar \u2192 Gemini", "warn", 6000))

    # ------------------------------------------------------------ qurish
    def _build_topbar(self):
        top = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        top.grid(row=0, column=1, sticky="ew", padx=(10, 14), pady=(10, 4))
        self.top_frame = top
        row = ctk.CTkFrame(top, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=8)
        ctk.CTkLabel(row, text="1", width=26, height=26, corner_radius=13, fg_color=ACCENT,
                     text_color=ON_ACCENT, font=ctk.CTkFont(weight="bold")).pack(side="left")
        ctk.CTkLabel(row, text="Funksiyalar", font=ctk.CTkFont(size=14, weight="bold")
                     ).pack(side="left", padx=(8, 14))
        nav = dict(height=34, corner_radius=8, fg_color=NAV_BG, hover_color=NAV_HOVER, text_color=NAV_TEXT,
                   border_width=1, border_color=BORDER)
        ctk.CTkButton(row, text="Rasm ochish", width=110, command=self.open_image, **nav).pack(side="left", padx=3)
        ctk.CTkButton(row, text="Clipboard'dan", width=120, command=self.paste_image, **nav).pack(side="left", padx=3)
        ctk.CTkButton(row, text="Qirqish", width=90, command=self.open_crop, **nav).pack(side="left", padx=3)
        ctk.CTkButton(row, text="Tozalash", width=100, command=self.clear_all, **nav).pack(side="left", padx=3)
        self.btn_ocr = ctk.CTkButton(row, text="\u26A1  LaTeX'ga o'girish", width=170, height=34, corner_radius=8,
                                     fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                                     font=ctk.CTkFont(weight="bold"), command=self.run_ocr)
        self.btn_ocr.pack(side="left", padx=(10, 3))
        self.progress = ctk.CTkProgressBar(row, mode="indeterminate", width=110, height=6)
        self.status = ctk.CTkLabel(row, text="Rasm tanlang yoki Ctrl+V bosing", anchor="w", justify="left",
                                   text_color=MUTED)
        self.status.pack(side="left", padx=8, fill="x", expand=True)

    def _build_sidebar(self):
        side = ctk.CTkFrame(self, corner_radius=14, fg_color=CARD, width=176)
        side.grid(row=0, column=0, rowspan=3, sticky="ns", padx=(14, 0), pady=(10, 14))
        side.grid_propagate(False)
        logo_key = self.cfg.get("palette", "kok")
        if logo_key not in LOGO_PNG_B64:
            logo_key = "kok"
        logo_pil = Image.open(io.BytesIO(base64.b64decode(LOGO_PNG_B64[logo_key])))
        self.logo_img = ctk.CTkImage(light_image=logo_pil, dark_image=logo_pil, size=(150, 92))
        ctk.CTkLabel(side, image=self.logo_img, text="").pack(pady=(14, 2), padx=10)
        ctk.CTkLabel(side, text="BrailleMath", font=ctk.CTkFont(size=13, weight="bold")
                     ).pack(pady=(0, 12), padx=10)
        items = [("Asosiy", self.show_main), ("PDF \u2192 Brayl", self.open_pdf), ("Tarix", self.open_history),
                 ("Lug'at", lambda: self.open_settings("Lug'at")),
                 ("Sozlamalar", lambda: self.open_settings("Gemini")),
                 ("Ko'rinish", lambda: self.open_settings("Ko'rinish")),
                 ("Haqida", lambda: self.open_settings("Haqida"))]
        for text, cmd in items:
            ctk.CTkButton(side, text=text, anchor="w", height=38, corner_radius=8, fg_color=NAV_BG,
                          hover_color=NAV_HOVER, text_color=NAV_TEXT, border_width=1, border_color=BORDER,
                          command=cmd).pack(fill="x", padx=10, pady=4)
        self.engine_lbl = ctk.CTkLabel(side, text="Brayl dvigateli: tekshirilmoqda...", text_color=MUTED,
                                       anchor="w", justify="left", wraplength=150, cursor="hand2")
        self.engine_lbl.pack(side="bottom", padx=12, pady=14, fill="x")
        self.engine_lbl.bind("<Button-1>", lambda e: self.open_settings("Brayl"))

    def open_history(self):
        self._show_panel("tarix", HistoryPanel(self, self))

    def _update_warn_menu(self):
        if self.braille_warns:
            vals = [f"{len(self.braille_warns)} ta ogohlantirish"] + [str(w)[:70] for w in self.braille_warns[:50]]
        else:
            vals = ["Ogohlantirish yo'q"]
        self.warn_menu.configure(values=vals)
        self.warn_menu.set(vals[0])

    def _export_one(self, choice):
        if choice == "Eksport...":
            return
        self.export_menu.set("Eksport...")
        if not self._can_save():
            self.toast("Eksport uchun Brayl natijasi kerak", "warn")
            return
        if choice == "Rasm (.png)" and self.original is None:
            self.toast("Rasm yo'q", "warn")
            return
        table = {".txt (Unicode)": ".txt", ".tex (LaTeX)": ".tex", ".json (ma'lumot)": ".json",
                 "Rasm (.png)": ".png"}
        ext = table[choice]
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(defaultextension=ext, initialfile=f"formula_{stamp}{ext}",
                                            filetypes=[(choice, "*" + ext)])
        if not path:
            return
        try:
            if ext == ".txt":
                with open(path, "w", encoding="utf-8") as f:
                    f.write(bc.build_unicode_txt(self.braille_lines))
            elif ext == ".tex":
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self._latex() + "\n")
            elif ext == ".json":
                meta = {"latex": self._latex(), "braille": "\n".join(self.braille_lines),
                        "ogohlantirishlar": self.braille_warns,
                        "tekshiruv": "avtomatik (mutaxassis tasdig'isiz)",
                        "saqlangan_vaqt": datetime.datetime.now().isoformat(timespec="seconds")}
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(meta, f, ensure_ascii=False, indent=2)
            else:
                self.original.save(path)
        except Exception as e:  # noqa
            self.toast(f"Eksport bo'lmadi: {e}", "err", 7000)
            return
        self.toast("Eksport qilindi: " + os.path.basename(path), "ok", 4000)

    def _card(self, parent, row, col, num, title, hint="", colspan=1, h=None, fill=None):
        outer = ctk.CTkFrame(parent, corner_radius=16, fg_color=fill or CARD, border_width=1, border_color=BORDER,
                             width=10, height=h or 10)
        outer.grid(row=row, column=col, columnspan=colspan, sticky="nsew", padx=6, pady=6)
        outer.grid_propagate(False)
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(outer, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        if num is not None:
            ctk.CTkLabel(head, text=str(num), width=26, height=26, corner_radius=13, fg_color=ACCENT,
                         text_color=ON_ACCENT, font=ctk.CTkFont(weight="bold")).pack(side="left")
        ctk.CTkLabel(head, text=title, text_color=TITLE, font=ctk.CTkFont(size=15, weight="bold")
                     ).pack(side="left", padx=(0 if num is None else 8, 8))
        if hint:
            ctk.CTkLabel(head, text=hint, text_color=MUTED, font=ctk.CTkFont(size=11)).pack(side="left")
        body = ctk.CTkFrame(outer, fg_color="transparent", width=10, height=10)
        body.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        body.grid_propagate(False)
        body.grid_columnconfigure(0, weight=1)
        return outer, head, body

    def _build_body(self):
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=1, column=1, sticky="nsew", padx=(10, 14), pady=0)
        self.main_frame = main
        self._panels = {"main": main}
        main.grid_columnconfigure(0, weight=1, uniform="a")
        main.grid_columnconfigure(1, weight=1, uniform="a")
        main.grid_columnconfigure(2, weight=1, uniform="a")
        main.grid_rowconfigure(0, weight=1, uniform="r")
        main.grid_rowconfigure(1, weight=1, uniform="r")

        # 2. Kiritish (chapda, asl rasm faqat shu yerda ko'rsatiladi)
        _o, _h, b1 = self._card(main, 0, 0, None, "Manba tasviri", "")
        b1.grid_rowconfigure(0, weight=1)
        self.img_box = ctk.CTkFrame(b1, corner_radius=10, width=10, height=10, fg_color=IMG_BOX)
        self.img_box.grid(row=0, column=0, sticky="nsew")
        self.img_box.pack_propagate(False)
        self.img_label = ctk.CTkLabel(self.img_box, text=HINT_IMAGE, text_color=MUTED, justify="center")
        self.img_label.pack(expand=True, fill="both", padx=8, pady=8)
        self.img_box.bind("<Configure>", lambda e: self._debounce("imgs", self._redraw_images))


        # 3. LaTeX kodi va matematik klaviatura
        _o, h2, b2 = self._card(main, 0, 1, None, "Matn kiritish", "Formulani $...$ ichiga yozing", fill=CARD_COOL)
        ctk.CTkButton(h2, text="Matnni o'qish", width=120, height=26,
                      command=self._pipeline).pack(side="right", padx=6)
        ctk.CTkButton(h2, text="Nusxalash", width=90, height=26, fg_color="transparent", border_width=1,
                      text_color=("gray20", "gray80"), command=self.copy_latex).pack(side="right", padx=6)
        menu = ctk.CTkOptionMenu(h2, values=["Misollar..."] + [e[0] for e in EXAMPLES], width=170,
                                 command=self._pick_example)
        menu.set("Misollar...")
        menu.pack(side="right")
        b2.grid_rowconfigure(0, weight=1)
        self.text = ctk.CTkTextbox(b2, width=10, height=10, wrap="word", corner_radius=10, fg_color=CARD2,
                                   font=ctk.CTkFont(family="Consolas", size=17))
        self.text.grid(row=0, column=0, sticky="nsew")
        self.text.bind("<KeyRelease>", lambda e: self._on_latex_edit())
        pal = ctk.CTkFrame(b2, fg_color="transparent")
        pal.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        per_row = 8
        for c in range(per_row):
            pal.grid_columnconfigure(c, weight=1, uniform="pal")
        for i, (label, snippet, back) in enumerate(PALETTE):
            ctk.CTkButton(pal, text=label, width=30, height=28, corner_radius=6,
                          fg_color=("gray78", "#1d2a44"), hover_color=("gray68", "#2a3b5e"),
                          text_color=("gray10", "gray95"), font=ctk.CTkFont(size=13),
                          command=lambda s=snippet, b=back: self._insert_snippet(s, b)
                          ).grid(row=i // per_row, column=i % per_row, padx=2, pady=2, sticky="ew")

        # 4. LaTeX natija (formula chizmasi)
        _o, _h, b3 = self._card(main, 0, 2, None, "Formula preview", "")
        b3.grid_rowconfigure(0, weight=1)
        self.render_box = ctk.CTkFrame(b3, corner_radius=10, width=10, height=10, fg_color="white")
        self.render_box.grid(row=0, column=0, sticky="nsew")
        self.render_box.pack_propagate(False)
        self.render_label = ctk.CTkLabel(self.render_box, text="—", text_color="gray50")
        self.render_label.pack(expand=True, fill="both", padx=6, pady=6)
        self.render_box.bind("<Configure>", lambda e: self._debounce("imgs", self._redraw_images))

        # 5. Brayl (o'ngda)
        _o, h4, b4 = self._card(main, 1, 0, None, "Brayl chiqish paneli", "Nemeth (xalqaro)", colspan=2, fill=CARD_WARM)
        self.view_seg = ctk.CTkSegmentedButton(h4, values=["Nuqtalar", "Belgilar"], command=self._switch_view)
        self.view_seg.set("Nuqtalar")
        self.view_seg.pack(side="right")
        b4.grid_rowconfigure(0, weight=1)
        self.dots_frame = ctk.CTkFrame(b4, fg_color=DOT_BG, corner_radius=10, width=10, height=10)
        self.dots_frame.grid(row=0, column=0, sticky="nsew")
        self.dots_frame.grid_propagate(False)
        self.dots_frame.grid_rowconfigure(0, weight=1)
        self.dots_frame.grid_columnconfigure(0, weight=1)
        self.dots_canvas = tk.Canvas(self.dots_frame, bg=DOT_BG, highlightthickness=0, width=10, height=10)
        vb = ctk.CTkScrollbar(self.dots_frame, orientation="vertical", command=self.dots_canvas.yview)
        hb = ctk.CTkScrollbar(self.dots_frame, orientation="horizontal", command=self.dots_canvas.xview)
        self.dots_canvas.configure(xscrollcommand=hb.set, yscrollcommand=vb.set)
        self.dots_canvas.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        vb.grid(row=0, column=1, sticky="ns")
        hb.grid(row=1, column=0, sticky="ew")
        self.u_text = ctk.CTkTextbox(b4, width=10, height=10, wrap="none", corner_radius=10, fg_color=CARD2,
                                     font=ctk.CTkFont(family="Segoe UI Symbol", size=24))
        self.u_text.grid(row=0, column=0, sticky="nsew")
        self.u_text.grid_remove()
        info = ctk.CTkFrame(b4, fg_color="transparent")
        info.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.braille_info = ctk.CTkLabel(info, text="Brayl natijasi shu yerda chiqadi", anchor="w",
                                         justify="left", text_color=MUTED, wraplength=420)
        self.braille_info.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(info, text="Nusxalash", width=90, height=26, fg_color="transparent", border_width=1,
                      text_color=("gray20", "gray80"), command=self.copy_braille).pack(side="right")

        # 6. Saqlash va oxirgi amallar (pastki qator)
        _o, _h, b5 = self._card(main, 1, 2, None, "Tekshiruv va saqlash", "", fill=CARD_WARM)
        row5 = ctk.CTkFrame(b5, fg_color="transparent")
        row5.pack(fill="both", expand=True)
        self.check_lbl = ctk.CTkLabel(row5, text="Avtomatik tekshiruv: kutilmoqda", text_color=MUTED,
                                      anchor="w", justify="left", wraplength=260)
        self.check_lbl.pack(fill="x", pady=(4, 10))
        self.warn_menu = ctk.CTkOptionMenu(row5, values=["Ogohlantirish yo'q"], command=lambda v: None)
        self.warn_menu.pack(fill="x", pady=4)
        self.export_menu = ctk.CTkOptionMenu(row5, values=["Eksport...", ".txt (Unicode)", ".tex (LaTeX)",
                                                           ".json (ma'lumot)", "Rasm (.png)"],
                                             command=self._export_one)
        self.export_menu.set("Eksport...")
        self.export_menu.pack(fill="x", pady=4)
        self.save_hint = ctk.CTkLabel(row5, text="", text_color=MUTED, anchor="w")
        self.save_hint.pack(fill="x", pady=(6, 0))
        self.btn_save = ctk.CTkButton(row5, text="\U0001F4BE  Saqlash (.brf)", height=46, state="disabled",
                                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                                      font=ctk.CTkFont(size=15, weight="bold"), command=self.save_package)
        self.btn_save.pack(fill="x", side="bottom", pady=(8, 0))
        self._refresh_save()

    # ------------------------------------------------------------ yordamchi
    def _bind_keys(self):
        self.bind_all("<Control-o>", lambda e: self.open_image())
        self.bind_all("<Control-s>", lambda e: self.save_package())
        self.bind_all("<Control-Return>", lambda e: self.run_ocr())
        self.bind_all("<Control-v>", self._on_ctrl_v)

    def _on_ctrl_v(self, event):
        w = self.focus_get()
        if isinstance(w, (tk.Text, tk.Entry)):
            return None
        self.paste_image()
        return "break"

    def _debounce(self, name, fn, ms=150):
        job = self._jobs.get(name)
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._jobs[name] = self.after(ms, fn)

    def _say(self, text, color=None):
        self.status.configure(text=text, text_color=color or "gray55")

    def toast(self, text, kind="info", ms=3500):
        colors = {"info": "#3a3f47", "ok": OK_COLOR, "err": "#c0392b", "warn": "#9a6b00"}
        if self._toast is not None:
            try:
                self._toast.destroy()
            except Exception:
                pass
        frame = ctk.CTkFrame(self, fg_color=colors.get(kind, colors["info"]), corner_radius=12)
        ctk.CTkLabel(frame, text=text, text_color="white", wraplength=760, justify="left",
                     font=ctk.CTkFont(size=13)).pack(padx=18, pady=10)
        frame.place(relx=0.5, rely=0.985, anchor="s")
        frame.lift()
        self._toast = frame

        def kill(f=frame):
            try:
                f.destroy()
            except Exception:
                pass
            if self._toast is f:
                self._toast = None

        self.after(ms, kill)

    def _busy(self, on):
        if on:
            self.progress.pack(side="left", padx=8, before=self.status)
            self.progress.start()
            self.btn_ocr.configure(state="disabled")
        else:
            self.progress.stop()
            self.progress.pack_forget()
            self.btn_ocr.configure(state="normal")

    def _show_panel(self, name, widget=None):
        """Asosiy maydon o'rnida panel ko'rsatadi. Yangi oyna ochilmaydi.
        name: 'main', 'pdf', 'tarix', 'sozlamalar', 'qirqish'."""
        if widget is not None:
            old = self._panels.get(name)
            if old is not None and old is not widget:
                old.destroy()
            self._panels[name] = widget
        if name not in self._panels:
            return
        for n, w in self._panels.items():
            if n != name:
                w.grid_remove()
        if name == "main":
            # yuqori panel (rasm, LaTeX tugmalari) faqat asosiy bo'limda ko'rinadi
            self.top_frame.grid(row=0, column=1, sticky="ew", padx=(10, 14), pady=(10, 4))
            self._panels[name].grid(row=1, column=1, sticky="nsew", padx=(10, 14), pady=0)
        else:
            self.top_frame.grid_remove()
            self._panels[name].grid(row=0, column=1, rowspan=2, sticky="nsew", padx=(10, 14), pady=(10, 14))

    def open_pdf(self):
        if self.pdf_panel is None:
            self.pdf_panel = PdfPanel(self, self)
        self._show_panel("pdf", self.pdf_panel)

    def show_main(self):
        self._show_panel("main")

    def toggle_theme(self):
        mode = "dark" if self.sw_theme.get() else "light"
        ctk.set_appearance_mode(mode)
        self.cfg["theme"] = mode
        save_config(self.cfg)

    def open_settings(self, tab="Gemini"):
        panel = self._panels.get("sozlamalar")
        if panel is None:
            panel = SettingsPanel(self, self, tab)
        else:
            panel.tv.set(tab)
        self._show_panel("sozlamalar", panel)

    def set_api_key(self, key, remember):
        key = (key or "").strip()
        if not valid_key(key):
            return False, "Bu kalitga o'xshamaydi (bo'sh joy yoki boshqa matn bor). Qayta nusxalang."
        self.api_key = key
        self.cfg["remember"] = bool(remember)
        if remember:
            where = save_key(key, self.cfg)
            return True, "Kalit saqlandi (Windows xavfsiz ombori)" if where == "keyring" else "Kalit saqlandi (fayl)"
        save_config(self.cfg)
        return True, "Kalit shu seans uchun ishlatiladi, saqlanmaydi"

    # ------------------------------------------------------------ Brayl dvigateli holati
    def _check_engine(self):
        def work():
            ok, msg = self.engine.detect()
            self.after(0, self._engine_label)
            if not ok:
                self.after(0, lambda: self.toast("Brayl dvigateli topilmadi. Sozlamalar → Brayl", "warn", 6000))

        threading.Thread(target=work, daemon=True).start()

    def _engine_label(self):
        if self.engine.ok:
            self.engine_lbl.configure(text=f"Brayl dvigateli: ✓ MathCAT {self.engine.version}", text_color=OK_COLOR)
        else:
            self.engine_lbl.configure(text="Brayl dvigateli: ✗ topilmadi", text_color=ERR_COLOR)

    # ------------------------------------------------------------ rasm
    def _set_original(self, img, name):
        self.original = img.convert("RGB")
        self.src_name = name
        self._say(name)
        self._redraw_images()

    def open_image(self):
        path = filedialog.askopenfilename(filetypes=[("Rasmlar", "*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff")])
        if path:
            try:
                self._set_original(Image.open(path), os.path.basename(path))
            except Exception as e:  # noqa
                self.toast(f"Rasmni ochib bo'lmadi: {e}", "err")

    def paste_image(self):
        data = ImageGrab.grabclipboard()
        if isinstance(data, Image.Image):
            self._set_original(data, "Clipboard'dan olindi")
        elif isinstance(data, list) and data:
            try:
                self._set_original(Image.open(data[0]), os.path.basename(data[0]))
            except Exception:
                self.toast("Clipboard'dagi fayl rasm emas", "warn")
        else:
            self.toast("Clipboard'da rasm yo'q. Win+Shift+S bilan formulani qirqib oling", "warn")

    def _show(self, label, pil, box, attr, pad=16, max_scale=3.0):
        bw, bh = box.winfo_width() - pad, box.winfo_height() - pad
        if bw < 40 or bh < 40:
            bw, bh = 400, 200
        w, h = pil.size
        r = min(bw / w, bh / h, max_scale)
        size = (max(1, int(w * r)), max(1, int(h * r)))
        cimg = ctk.CTkImage(light_image=pil, dark_image=pil, size=size)
        setattr(self, attr, cimg)
        # Oxirgi 8 ta tasvirni saqlaymiz, Tk ularni erta yig'ib yubormasligi uchun
        self._img_keep = (getattr(self, "_img_keep", []) + [cimg])[-8:]
        label.configure(image=cimg, text="")

    def _redraw_images(self):
        if self.original is not None:
            self._show(self.img_label, self.original, self.img_box, "_img_c")
        if self._render_pil is not None:
            self._show(self.render_label, self._render_pil, self.render_box, "_render_c", max_scale=1.0)

    def open_crop(self):
        if self.original is None:
            self.toast("Avval rasm tanlang", "warn")
            return
        img = self.original
        r = min(1000 / img.width, 540 / img.height, 4.0)
        dw, dh = max(1, int(img.width * r)), max(1, int(img.height * r))
        top = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        self._crop_photo = ImageTk.PhotoImage(img.resize((dw, dh), Image.LANCZOS))
        ctk.CTkLabel(top, text="Sichqoncha bilan faqat formulani o'rab oling, keyin 'Qirqish' ni bosing.",
                     text_color="gray60").pack(pady=(14, 6))
        cv = tk.Canvas(top, width=dw, height=dh, highlightthickness=0, cursor="crosshair", bg="white")
        cv.pack(padx=20)
        cv.create_image(0, 0, anchor="nw", image=self._crop_photo)
        sel = {"x0": 0, "y0": 0, "rect": None, "box": None}

        def clamp(v, hi):
            return max(0, min(v, hi))

        def press(e):
            sel["x0"], sel["y0"] = clamp(e.x, dw), clamp(e.y, dh)
            if sel["rect"] is not None:
                cv.delete(sel["rect"])
            sel["rect"] = cv.create_rectangle(sel["x0"], sel["y0"], sel["x0"], sel["y0"], outline="#e03131", width=2)

        def drag(e):
            if sel["rect"] is not None:
                cv.coords(sel["rect"], sel["x0"], sel["y0"], clamp(e.x, dw), clamp(e.y, dh))

        def release(e):
            x1, y1 = clamp(e.x, dw), clamp(e.y, dh)
            sel["box"] = (min(sel["x0"], x1), min(sel["y0"], y1), max(sel["x0"], x1), max(sel["y0"], y1))

        def apply():
            b = sel["box"]
            if not b or (b[2] - b[0]) < 8 or (b[3] - b[1]) < 8:
                self.toast("Avval formulani sichqoncha bilan o'rab oling", "warn")
                return
            crop = img.crop((int(b[0] / r), int(b[1] / r), int(b[2] / r), int(b[3] / r)))
            self.show_main()
            self._set_original(crop, "Qirqildi")

        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", drag)
        cv.bind("<ButtonRelease-1>", release)
        row = ctk.CTkFrame(top, fg_color="transparent")
        row.pack(pady=10)
        ctk.CTkButton(row, text="Qirqish", width=120, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=apply).pack(side="left", padx=6)
        ctk.CTkButton(row, text="Bekor qilish", width=120, fg_color="transparent", border_width=1,
                      text_color=("gray20", "gray80"), command=self.show_main).pack(side="left", padx=6)
        self._show_panel("qirqish", top)
    def run_ocr(self):
        if self.original is None:
            self.toast("Avval rasm tanlang (Ctrl+O) yoki Ctrl+V bosing", "warn")
            return
        if not self.api_key:
            self.toast("Gemini API kaliti kerak", "warn")
            self.open_settings("Gemini")
            return
        img = self.original
        if self.cfg.get("enhance"):
            img = preprocess(img,
                             scale=float(self.cfg.get("scale", 2.0)),
                             contrast=float(self.cfg.get("contrast", 1.3)),
                             sharpen=float(self.cfg.get("sharpen", 1.0)),
                             binarize=bool(self.cfg.get("binarize", False)),
                             threshold=int(self.cfg.get("threshold", 128)))
        model = self.cfg.get("model") if self.cfg.get("model") in GEMINI_MODELS else GEMINI_MODELS[0]
        self._busy(True)
        self.formula_diffs = []
        self._say("Gemini formulani o'qiyapti...")
        threading.Thread(target=self._ocr_worker, args=(img, self.api_key, model), daemon=True).start()

    def _ocr_worker(self, img, key, model):
        def on_retry(m, n):
            self.after(0, self._say, f"Server band ({m}), qayta urinyapman ({n}/3)...")

        try:
            latex, used = recognize(img, key, model, on_retry)
        except Exception as e:  # noqa
            self.after(0, self._ocr_done, None, e, model, model, None)
            return
        second = None
        try:
            alt = next((m for m in GEMINI_MODELS if m != used), used)
            second = recognize(img, key, alt)[0]
        except Exception:  # noqa
            second = None  # ikkinchi o'qish bo'lmasa, asosiy natija baribir ko'rsatiladi
        self.after(0, self._ocr_done, latex, None, used, model, second)

    def _ocr_done(self, latex, err, used, chosen, second=None):
        self._busy(False)
        if err:
            msg = explain_error(err)
            self._say("Xatolik: " + msg, ERR_COLOR)
            self.toast(msg, "err", 7000)
            if "kalit" in msg.lower():
                self.open_settings("Gemini")
            return
        self.text.delete("1.0", "end")
        self.text.insert("1.0", wrap_math(latex))
        self.formula_diffs = latex_diffs(latex, second) if second is not None else []
        note = f" ({chosen} band edi, {used} ishlatildi)" if used != chosen else ""
        self._say("Tayyor. 2-bo'limdagi asl rasm bilan solishtiring." + note, OK_COLOR)
        self._pipeline()

    # ------------------------------------------------------------ LaTeX -> formula -> Brayl
    def _latex(self):
        # Matnning o'zi (satr uzilishlari saqlanadi); formulalar split_parts da tozalanadi.
        return self.text.get("1.0", "end").strip()

    def _on_latex_edit(self):
        # Matn o'zgardi: eski natija eskirgan, lekin qayta hisoblash faqat tugma bilan.
        self.formula_diffs = []
        self._refresh_save()

    def _pick_example(self, label):
        for name, latex in EXAMPLES:
            if name == label:
                self.text.delete("1.0", "end")
                self.text.insert("1.0", wrap_math(latex))
                self._on_latex_edit()
                self._pipeline()
                break

    def _insert_snippet(self, snippet, back):
        # Belgilar $...$ ichiga qo'yiladi; kursor formula ichida qoladi.
        self.text.insert("insert", f"${snippet}$")
        if back:
            try:
                self.text.mark_set("insert", f"insert-{back + 1}c")
            except Exception:
                pass
        self.text.focus_set()
        self._on_latex_edit()

    def _pipeline(self):
        # Har qanday xato Brayl panelida ko'rinsin (konsolga qaramasdan).
        try:
            self._pipeline_inner()
        except Exception as e:  # noqa
            import traceback
            traceback.print_exc()
            self._clear_braille("Xatolik: " + str(e)[:300], error=True)

    def _pipeline_inner(self):
        raw = self._latex()
        parts = split_parts(raw)
        if not parts:
            self._render_pil = None
            self.render_label.configure(image=None, text="—")
            self._render_c = None
            self._clear_braille("Brayl natijasi shu yerda chiqadi")
            return
        self._render_parts(parts)
        maths = [c for is_math, c in parts if is_math]
        if not maths:
            # Oddiy matn: Brayl darhol, ip (thread) va MathCAT kerak emas.
            self._seq += 1
            seq = self._seq
            try:
                letters = bc.load_letters()
                if not letters:
                    raise RuntimeError("braille_letters.json topilmadi yoki bo'sh: " + bc.LETTERS_PATH)
                braille = "".join(bc.text_to_braille(c, letters) for _is_m, c in parts)
                self._braille_done(seq, {"ok": True, "braille": braille}, None)
            except Exception as e:  # noqa
                import traceback
                traceback.print_exc()
                self._braille_done(seq, None, str(e))
            return
        self._convert_braille(parts)

    def _render_parts(self, parts):
        try:
            self._render_pil = render_preview(parts)
            self._redraw_images()
        except Exception as e:  # noqa
            import traceback
            traceback.print_exc()
            self._render_pil = None
            self.render_label.configure(image=None, text="Ko'rsatib bo'lmadi: " + str(e)[:120])
            self._render_c = None

    def _render_formula(self, latex):
        try:
            self._render_pil = render_latex(latex)
            self._redraw_images()
        except Exception:
            self._render_pil = None
            self.render_label.configure(image=None,
                                        text="Ko'rsatib bo'lmadi\n(bu faqat ko'rinish, Brayl'ga ta'sir qilmaydi)")
            self._render_c = None

    def _convert_braille(self, parts):
        self._seq += 1
        seq = self._seq
        self.braille_info.configure(text="Brayl'ga o'tkazilyapti...", text_color="gray55")
        threading.Thread(target=self._braille_worker, args=(seq, parts), daemon=True).start()

    def _braille_worker(self, seq, parts):
        """Formulalarni MathCAT (Nemeth), oddiy matnni o'zbek Brayl alifbosi bilan o'giradi."""
        try:
            letters = bc.load_letters()
            pieces = []
            for is_math, content in parts:
                if is_math:
                    res = self.engine.convert_one(content)
                    if not res or not res.get("ok"):
                        raise RuntimeError((res or {}).get("error", "formula Brayl'ga o'tmadi"))
                    pieces.append(res["braille"])
                else:
                    pieces.append(bc.text_to_braille(content, letters))
            res, err = {"ok": True, "braille": "".join(pieces)}, None
        except Exception as e:  # noqa
            import traceback
            traceback.print_exc()
            res, err = None, str(e)
        self.after(0, self._braille_done, seq, res, err)

    def _braille_done(self, seq, res, err):
        if seq != self._seq:
            return
        self._engine_label()
        if err or not res or not res.get("ok"):
            msg = err or (res or {}).get("error", "noma'lum xato")
            self._clear_braille("Brayl'ga o'tkazib bo'lmadi: " + msg[:300], error=True)
            return
        self.braille = res["braille"]
        self.braille_error = ""
        self._apply_braille()

    def _clear_braille(self, message, error=False):
        self.braille = ""
        self.braille_lines = []
        self.braille_warns = []
        self.braille_error = message if error else ""
        self.dots_canvas.delete("all")
        self.u_text.configure(state="normal")
        self.u_text.delete("1.0", "end")
        self.u_text.configure(state="disabled")
        self.braille_info.configure(text=message, text_color=ERR_COLOR if error else "gray55")
        self._refresh_save()

    def _apply_braille(self):
        lines, warns = bc.wrap_cells(self.braille, self.cells)
        bad = bc.bad_cells(self.braille)
        if bad:
            warns.append(f"{len(bad)} ta belgi 6 nuqtali emas (printerda '?' bo'ladi)")
        self.braille_lines, self.braille_warns = lines, warns
        draw_cells(self.dots_canvas, lines, cell_w=self.dot_size, line_gap=max(10, self.dot_size // 2))
        self.u_text.configure(state="normal")
        self.u_text.delete("1.0", "end")
        self.u_text.insert("1.0", "\n".join(lines))
        self.u_text.configure(state="disabled")
        pages = len(bc.paginate(lines, self.lpp))
        txt = f"{len(lines)} qator, {pages} sahifa  |  qator: {self.cells} katak"
        if warns:
            txt += "\n⚠ " + "; ".join(warns)
        self.braille_info.configure(text=txt, text_color=WARN_COLOR if warns else "gray55")
        self._refresh_save()

    def schedule_relayout(self):
        self._debounce("relayout", self.relayout, 200)

    def relayout(self):
        if self.braille:
            self._apply_braille()

    def _switch_view(self, value):
        if value == "Nuqtalar":
            self.u_text.grid_remove()
            self.dots_frame.grid()
        else:
            self.dots_frame.grid_remove()
            self.u_text.grid()

    def copy_braille(self):
        if not self.braille_lines:
            self.toast("Hali Brayl natijasi yo'q", "warn")
            return
        self.clipboard_clear()
        self.clipboard_append("\n".join(self.braille_lines))
        self.toast("Brayl belgilari nusxalandi", "ok", 2000)

    def copy_latex(self):
        self.clipboard_clear()
        self.clipboard_append(self._latex())
        self.toast("LaTeX nusxalandi", "ok", 2000)

    # ------------------------------------------------------------ saqlash
    def _can_save(self):
        return bool(self.braille_lines and not self.braille_error)

    def _update_check(self):
        """Brayl belgilarini avtomatik tekshiradi. Natija self.suspect_list ga yoziladi."""
        self.suspect_list = []
        if not getattr(self, "braille_lines", None) or getattr(self, "braille_error", ""):
            self.check_lbl.configure(text="Avtomatik tekshiruv: Brayl natijasi yo'q", text_color=MUTED)
            return
        diffs = getattr(self, "formula_diffs", [])
        self.suspect_list = list(bc.bad_cells(self.braille)) + [
            f"'{a}' o'rniga '{b}'" for a, b in diffs]
        if self.suspect_list:
            # Neytral xabar: nima farq qilgani ko'rsatiladi, qo'rqitmasdan.
            shown = self.suspect_list[:3]
            more = len(self.suspect_list) - len(shown)
            detail = "; ".join(shown) + (f" va yana {more} ta" if more > 0 else "")
            self.check_lbl.configure(
                text=f"Tekshirish uchun: {detail}. Matnni tuzatib, qayta o'qishingiz mumkin. "
                     "Saqlasangiz, fayl 'tekshiruvdan o'tmagan' deb belgilanadi.",
                text_color=MUTED)
        else:
            self.check_lbl.configure(text="✓ Avtomatik tekshiruv: belgilar xatosiz", text_color=OK_COLOR)

    def _refresh_save(self):
        self._update_check()
        self._update_warn_menu()
        ok = self._can_save()
        self.btn_save.configure(state="normal" if ok else "disabled")
        if ok:
            self.save_hint.configure(text="")
        elif not self.braille_lines:
            self.save_hint.configure(text="Avval Brayl natijasi chiqsin")
        else:
            self.save_hint.configure(text="Xatolik tufayli saqlash mumkin emas")

    def save_package(self):
        if not self._can_save():
            self.toast("Saqlash uchun Brayl natijasi kerak", "warn")
            return
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(defaultextension=".brf", initialfile=f"formula_{stamp}.brf",
                                            filetypes=[("BRF (Brayl printeri uchun)", "*.brf")])
        if not path:
            return
        base = os.path.splitext(path)[0]
        latex = self._latex()
        try:
            with open(base + ".brf", "wb") as f:
                f.write(bc.build_brf(self.braille_lines, self.lpp).encode("ascii"))
            with open(base + ".txt", "w", encoding="utf-8") as f:
                f.write(bc.build_unicode_txt(self.braille_lines))
            with open(base + ".tex", "w", encoding="utf-8") as f:
                f.write(latex + "\n")
            if self.original is not None:
                self.original.save(base + "_rasm.png")
            meta = {
                "latex": latex,
                "braille": "\n".join(self.braille_lines),
                "braille_kodi": "Nemeth (MathCAT " + str(self.engine.version) + "), O'zbekiston standarti emas",
                "katak_qatorda": self.cells,
                "qator_sahifada": self.lpp,
                "ogohlantirishlar": self.braille_warns,
                "manba_rasm": self.src_name,
                "tekshiruv": "avtomatik (mutaxassis tasdig'isiz)",
                "tasdiqlandi": False,
                "shubhali_belgilar": getattr(self, "suspect_list", []),
                "saqlangan_vaqt": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            with open(base + ".json", "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)
        except Exception as e:  # noqa
            self.toast(f"Saqlab bo'lmadi: {e}", "err", 7000)
            return
        add_history({"vaqt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "latex": latex,
                     "braille": "\n".join(self.braille_lines), "fayl": os.path.basename(base)})
        self.toast("Saqlandi: " + os.path.basename(base) + " (.brf, .txt, .tex, .json, rasm)", "ok", 5000)
        self._say("Saqlandi: " + os.path.dirname(path), OK_COLOR)

    def _blank(self):
        # Shaffof 1x1 rasm: eski rasmni almashtiradi
        if getattr(self, "_blank_img", None) is None:
            from PIL import Image
            pil = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
            self._blank_img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(1, 1))
        return self._blank_img

    def clear_all(self):
        self.original = None
        self.src_name = ""
        self._render_pil = None
        try:
            self.img_label.configure(image=self._blank(), text=HINT_IMAGE)
        except Exception:  # noqa
            pass
        try:
            self.render_label.configure(image=self._blank(), text="—")
        except Exception:  # noqa
            pass
        self._img_c = self._render_c = None
        self.text.delete("1.0", "end")
        self._seq += 1
        self._clear_braille("Brayl natijasi shu yerda chiqadi")
        self._say("Rasm tanlang yoki Ctrl+V bosing")

if __name__ == "__main__":
    App().mainloop()
