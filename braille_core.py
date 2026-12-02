"""
braille_core.py: Brayl mantiqi (oynasiz). Asosiy dastur shuni ishlatadi.

- BRF (printer fayli) jadvali, qatorlarga va sahifalarga bo'lish
- 32-bitli ishchi jarayon (braille_worker.py) bilan aloqa
- Lug'at uchun matematik belgilar ro'yxati va harflar jadvali
"""
import json
import os
import re
import shutil
import subprocess
import sys

FROZEN = getattr(sys, "frozen", False)
# .exe ichida __file__ vaqtinchalik papkaga ishora qiladi; shuning uchun .exe joylashgan papka olinadi
APP_DIR = (os.path.dirname(os.path.abspath(sys.executable)) if FROZEN
           else os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(APP_DIR, "braille_worker.py")
LETTERS_PATH = os.path.join(APP_DIR, "braille_letters.json")
MARK = "@@RESULT@@"
BRAILLE_SPACE = "⠀"
PUNCTUATION = {
    ",": "\u2802",  # ⠂ vergul
    ".": "\u2832",  # ⠲ nuqta
    "?": "\u2826",  # ⠦ so'roq
    "!": "\u2816",  # ⠖ undov
    ":": "\u2812",  # ⠒ ikki nuqta
    ";": "\u2806",  # ⠆ nuqtali vergul
    "-": "\u2824",  # ⠤ chiziqcha
}
# Shimoliy Amerika Brayl ASCII (BRF) jadvali: indeks = nuqtalar (1=1, 2=2, 3=4, 4=8, 5=16, 6=32)
BRF_TABLE = " A1B'K2L@CIF/MSP\"E3H9O6R^DJG>NTQ,*5<-U8V.%[$+X!&;:4\\0Z7(_?W]#Y)="

NABCC_CHECK = {  # xalqaro lotin harflari, jadvalni tekshirish uchun
    "A": "⠁", "B": "⠃", "C": "⠉", "D": "⠙", "E": "⠑", "F": "⠋",
    "G": "⠛", "H": "⠓", "I": "⠊", "J": "⠚", "K": "⠅", "L": "⠇",
    "M": "⠍", "N": "⠝", "O": "⠕", "P": "⠏", "Q": "⠟", "R": "⠗",
    "S": "⠎", "T": "⠞", "U": "⠥", "V": "⠧", "W": "⠺", "X": "⠭",
    "Y": "⠽", "Z": "⠵",
}


# ------------------------------------------------------------------ katak yordamchilari
def is_cell(ch):
    return 0x2800 <= ord(ch) <= 0x28FF


def dots_of(ch):
    """Belgi nuqtalari ro'yxati (1..8)."""
    if not is_cell(ch):
        return []
    v = ord(ch) - 0x2800
    return [i + 1 for i in range(8) if v >> i & 1]


def bad_cells(text):
    """6 nuqtali bo'lmagan yoki Brayl bo'lmagan belgilar (bo'sh joy va qator uzilishidan tashqari)."""
    bad = []
    for ch in text:
        if ch in ("\n", "\r", " ", "\f"):
            continue
        if not is_cell(ch) or ord(ch) > 0x283F:
            bad.append(ch)
    return bad


def cell_to_ascii(ch):
    if ch in (BRAILLE_SPACE, " "):
        return " "
    o = ord(ch)
    if 0x2800 <= o <= 0x283F:
        return BRF_TABLE[o - 0x2800]
    return "?"


# ------------------------------------------------------------------ qatorlarga bo'lish
def wrap_cells(text, width):
    """Brayl matnini `width` kataklik qatorlarga bo'ladi (bo'sh joyda).
    Qaytaradi: (qatorlar, ogohlantirishlar)."""
    width = max(5, int(width))
    lines, warns = [], []
    for para in text.split("\n"):
        words = [w for w in re.split("[⠀ ]+", para) if w]
        cur = ""
        for w in words:
            while len(w) > width:
                if cur:
                    lines.append(cur)
                    cur = ""
                lines.append(w[:width])
                w = w[width:]
                msg = "Juda uzun bo'lak qatorga sig'madi va qo'lda bo'lindi"
                if msg not in warns:
                    warns.append(msg)
            if not cur:
                cur = w
            elif len(cur) + 1 + len(w) <= width:
                cur += BRAILLE_SPACE + w
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines, warns


def paginate(lines, lines_per_page):
    n = max(1, int(lines_per_page))
    return [lines[i:i + n] for i in range(0, len(lines), n)] or [[]]


def build_brf(lines, lines_per_page=25):
    """BRF matni (ASCII). Sahifalar orasida sahifa uzilishi (\\f)."""
    pages = paginate(lines, lines_per_page)
    out_pages = []
    for page in pages:
        out_pages.append("\r\n".join("".join(cell_to_ascii(c) for c in ln) for ln in page))
    return "\f".join(out_pages) + "\r\n"


def build_unicode_txt(lines):
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ harflar jadvali
def load_letters(path=LETTERS_PATH):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("harflar", [])
    except Exception:
        return []


_DIGIT_CELLS = dict(zip("1234567890", "⠁⠃⠉⠙⠑⠋⠛⠓⠊⠚"))
NUMBER_SIGN = "⠼"
CAPITAL_SIGN = "⠠"


def text_letter_table(letters):
    """Faqat tasdiqlangan lotin harflarni oladi (ziddiyatli va 'ng' chiqariladi)."""
    table = {}
    for x in letters:
        if x.get("yozuv") != "lotin" or not x.get("unicode"):
            continue
        if x.get("holat") == "ZIDDIYATLI" or x.get("harf") == "ng":
            continue
        table[x["harf"]] = x["unicode"]
    return table


def text_to_braille(text, letters):
    """Oddiy o'zbekcha matnni Brayl belgilariga aylantiradi.
    Tanilmagan belgilar o'zgarmay qoldiriladi (bad_cells ogohlantiradi)."""
    table = text_letter_table(letters)
    keys = sorted(table, key=len, reverse=True)
    s = (text or "").translate(str.maketrans({
        "\u02bb": "'",  # ʻ
        "\u02bc": "'",  # ʼ
        "\u2018": "'",  # ‘
        "\u2019": "'",  # ’
        "`": "'",
    }))
    out = []
    i = 0
    in_digits = False
    while i < len(s):
        ch = s[i]
        if ch == "\n":
            out.append("\n")
            in_digits = False
            i += 1
            continue
        if ch.isspace():
            out.append(BRAILLE_SPACE)
            in_digits = False
            i += 1
            continue
        if ch.isdigit():
            if not in_digits:
                out.append(NUMBER_SIGN)
                in_digits = True
            out.append(_DIGIT_CELLS.get(ch, ch))
            i += 1
            continue
        in_digits = False
        matched = next((k for k in keys if s[i:i + len(k)].lower() == k), None)
        if matched:
            if ch.isupper():
                out.append(CAPITAL_SIGN)
            out.append(table[matched])
            i += len(matched)
            continue
        if ch == '"':
            prev = s[i - 1] if i > 0 else " "
            out.append("⠦" if (prev.isspace() or prev in "([{") else "⠴")
            i += 1
            continue
        if ch in PUNCTUATION:
            out.append(PUNCTUATION[ch])
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


# ------------------------------------------------------------------ ishchi jarayon bilan aloqa
class EngineError(Exception):
    pass


def find_mathcat_dir(extra_roots=()):
    """Dastur papkasidan libmathcat_py.pyd qidiradi (.venv ni o'tkazib yuboradi)."""
    skip = {".venv", "venv", "site-packages", "__pycache__", ".git", ".idea", "node_modules"}
    for root in [APP_DIR] + list(extra_roots):
        if not root or not os.path.isdir(root):
            continue
        for dp, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in skip]
            for f in files:
                lf = f.lower()
                if lf.startswith("libmathcat_py") and lf.endswith(".pyd"):
                    return dp
    return None


def python_candidates(preferred=None):
    cands = []
    if preferred:
        cands.append([preferred])
    if shutil.which("py"):
        cands += [["py", "-3.11-32"], ["py", "-3-32"]]
    if not FROZEN:  # .exe ichida sys.executable o'zi dastur bo'ladi, uni ishchi sifatida ishlatib bo'lmaydi
        cands.append([sys.executable])
    return cands


def _run(cmd, payload=b"", timeout=60):
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # oyna ochilmasin
    return subprocess.run(cmd, input=payload, capture_output=True, timeout=timeout, **kwargs)


def _parse(stdout, stderr=b""):
    text = stdout.decode("utf-8", errors="replace")
    for line in reversed(text.splitlines()):
        if line.startswith(MARK):
            return json.loads(line[len(MARK):])
    tail = stderr.decode("utf-8", errors="replace").strip().splitlines()[-3:]
    msg = "Ishchi jarayon javob bermadi"
    if tail:
        msg += ": " + " | ".join(tail)
    raise EngineError(msg)


class BrailleEngine:
    """LaTeX -> Nemeth Brayl. 32-bitli ishchi jarayon orqali ishlaydi."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.cmd = None
        self.mathcat_dir = None
        self.version = ""
        self.message = "Hali tekshirilmagan"
        self.ok = False

    def detect(self):
        """Dvigatelni topadi. Qaytaradi (ok, xabar)."""
        mdir = self.cfg.get("mathcat_dir")
        if not mdir or not os.path.isdir(mdir):
            mdir = find_mathcat_dir()
        if not mdir:
            self.ok = False
            self.message = ("MathCAT topilmadi. 'mathcat2' papkasini dastur papkasiga "
                            "(main.py yoniga) qo'ying.")
            return False, self.message
        errors = []
        if not os.path.isfile(WORKER):
            self.ok = False
            self.message = ("braille_worker.py topilmadi. U formula_ocr.py bilan bir papkada bo'lishi kerak: "
                            + APP_DIR)
            return False, self.message
        for cmd in python_candidates(self.cfg.get("worker_python")):
            try:
                p = _run(cmd + [WORKER, "--ping", mdir], timeout=40)
                res = _parse(p.stdout, p.stderr)
            except Exception as e:  # noqa
                errors.append(f"{' '.join(cmd)}: {type(e).__name__}")
                continue
            if res.get("ok"):
                self.cmd, self.mathcat_dir = cmd, mdir
                self.version = res.get("version", "")
                self.ok = True
                self.cfg["mathcat_dir"] = mdir
                self.message = (f"Tayyor (MathCAT {self.version}, Python {res.get('python')} "
                                f"{res.get('bits')}-bit)")
                return True, self.message
            errors.append(f"{' '.join(cmd)}: {res.get('error', '?')[:160]}")
        self.ok = False
        self.message = ("Brayl dvigateli ishga tushmadi. 32-bitli Python 3.11 va latex2mathml kerak.\n"
                        + "\n".join(errors[:3]))
        return False, self.message

    def convert(self, latexes):
        """LaTeX ro'yxatini Brayl'ga o'giradi. Har biriga {'ok','braille'|'error'} qaytaradi."""
        if not self.ok:
            ok, msg = self.detect()
            if not ok:
                raise EngineError(msg)
        payload = json.dumps({"items": list(latexes)}, ensure_ascii=False).encode("utf-8")
        try:
            p = _run(self.cmd + [WORKER, self.mathcat_dir], payload, timeout=120)
            res = _parse(p.stdout, p.stderr)
        except subprocess.TimeoutExpired:
            raise EngineError("Brayl dvigateli vaqtida javob bermadi")
        except EngineError:
            raise
        except Exception as e:  # noqa
            self.ok = False
            raise EngineError(f"{type(e).__name__}: {e}")
        if not res.get("ok"):
            self.ok = False
            raise EngineError(res.get("error", "noma'lum xato"))
        return res["results"]

    def convert_one(self, latex):
        return self.convert([latex])[0]


# ------------------------------------------------------------------ lug'at: matematik belgilar
def _digits():
    return [("Raqamlar", d, d) for d in "0123456789"]


GREEK_LOWER = [
    ("α", "alfa", r"\alpha"), ("β", "beta", r"\beta"), ("γ", "gamma", r"\gamma"),
    ("δ", "delta", r"\delta"), ("ε", "epsilon", r"\epsilon"), ("ζ", "zeta", r"\zeta"),
    ("η", "eta", r"\eta"), ("θ", "teta", r"\theta"), ("ι", "iota", r"\iota"),
    ("κ", "kappa", r"\kappa"), ("λ", "lambda", r"\lambda"), ("μ", "myu", r"\mu"),
    ("ν", "nyu", r"\nu"), ("ξ", "ksi", r"\xi"), ("π", "pi", r"\pi"),
    ("ρ", "ro", r"\rho"), ("σ", "sigma", r"\sigma"), ("τ", "tau", r"\tau"),
    ("υ", "upsilon", r"\upsilon"), ("φ", "fi", r"\phi"), ("χ", "xi", r"\chi"),
    ("ψ", "psi", r"\psi"), ("ω", "omega", r"\omega"),
]
GREEK_UPPER = [
    ("Γ", "Gamma", r"\Gamma"), ("Δ", "Delta", r"\Delta"), ("Θ", "Teta", r"\Theta"),
    ("Λ", "Lambda", r"\Lambda"), ("Ξ", "Ksi", r"\Xi"), ("Π", "Pi", r"\Pi"),
    ("Σ", "Sigma", r"\Sigma"), ("Φ", "Fi", r"\Phi"), ("Ψ", "Psi", r"\Psi"),
    ("Ω", "Omega", r"\Omega"),
]


def math_dictionary():
    """[(kategoriya, nom, latex), ...]"""
    d = []
    d += _digits()
    d += [
        ("Amallar", "Qo'shish  +", "+"), ("Amallar", "Ayirish  −", "-"),
        ("Amallar", "Ko'paytirish  ×", r"\times"), ("Amallar", "Ko'paytirish nuqta  ·", r"\cdot"),
        ("Amallar", "Bo'lish  ÷", r"\div"), ("Amallar", "Bo'lish  :", ":"),
        ("Amallar", "Plyus-minus  ±", r"\pm"),
        ("Taqqoslash", "Tenglik  =", "="), ("Taqqoslash", "Teng emas  ≠", r"\neq"),
        ("Taqqoslash", "Kichik  <", "<"), ("Taqqoslash", "Katta  >", ">"),
        ("Taqqoslash", "Kichik yoki teng  ≤", r"\le"), ("Taqqoslash", "Katta yoki teng  ≥", r"\ge"),
        ("Taqqoslash", "Taxminan teng  ≈", r"\approx"), ("Taqqoslash", "Aynan teng  ≡", r"\equiv"),
        ("Qavslar", "Oddiy qavs (a)", "(a)"), ("Qavslar", "To'rtburchak qavs [a]", "[a]"),
        ("Qavslar", "Figurali qavs {a}", r"\{a\}"), ("Qavslar", "Modul |a|", "|a|"),
        ("Daraja va indeks", "Daraja  x²", "x^2"), ("Daraja va indeks", "Daraja  x^n", "x^{n}"),
        ("Daraja va indeks", "Indeks  x₁", "x_1"), ("Daraja va indeks", "Indeks  x_n", "x_{n}"),
        ("Daraja va indeks", "Daraja va indeks", "x_i^2"), ("Daraja va indeks", "e^x", "e^{x}"),
        ("Kasr va ildiz", "Kasr  1/2", r"\frac{1}{2}"), ("Kasr va ildiz", "Kasr  a/b", r"\frac{a}{b}"),
        ("Kasr va ildiz", "Kasr ichida kasr", r"\frac{\frac{a}{b}}{c}"),
        ("Kasr va ildiz", "Kvadrat ildiz", r"\sqrt{x}"), ("Kasr va ildiz", "Kub ildiz", r"\sqrt[3]{x}"),
        ("Funksiyalar", "sin", r"\sin x"), ("Funksiyalar", "cos", r"\cos x"),
        ("Funksiyalar", "tg", r"\tan x"), ("Funksiyalar", "ctg", r"\cot x"),
        ("Funksiyalar", "log", r"\log x"), ("Funksiyalar", "ln", r"\ln x"),
        ("Funksiyalar", "f(x)", "f(x)"),
        ("Oliy matematika", "Limit", r"\lim_{x \to 0} f(x)"), ("Oliy matematika", "Cheksizlik  ∞", r"\infty"),
        ("Oliy matematika", "Yig'indi  Σ", r"\sum_{n=1}^{\infty} a_n"),
        ("Oliy matematika", "Ko'paytma  Π", r"\prod_{i=1}^{n} a_i"),
        ("Oliy matematika", "Integral  ∫", r"\int f(x) dx"),
        ("Oliy matematika", "Aniq integral", r"\int_a^b f(x) dx"),
        ("Oliy matematika", "Hosila  f′", "f'(x)"), ("Oliy matematika", "Hosila  dy/dx", r"\frac{dy}{dx}"),
        ("Oliy matematika", "Xususiy hosila  ∂", r"\frac{\partial f}{\partial x}"),
        ("Oliy matematika", "Strelka  →", r"x \to a"),
        ("To'plam va mantiq", "Tegishli  ∈", r"x \in A"), ("To'plam va mantiq", "Tegishli emas  ∉", r"x \notin A"),
        ("To'plam va mantiq", "Qism to'plam  ⊂", r"A \subset B"),
        ("To'plam va mantiq", "Birlashma  ∪", r"A \cup B"), ("To'plam va mantiq", "Kesishma  ∩", r"A \cap B"),
        ("To'plam va mantiq", "Bo'sh to'plam  ∅", r"\emptyset"),
        ("To'plam va mantiq", "Barcha uchun  ∀", r"\forall x"), ("To'plam va mantiq", "Mavjud  ∃", r"\exists x"),
        ("To'plam va mantiq", "Kelib chiqadi  ⇒", r"A \Rightarrow B"),
        ("To'plam va mantiq", "Teng kuchli  ⇔", r"A \Leftrightarrow B"),
        ("Matritsa", "Matritsa 2×2", r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}"),
    ]
    d += [("Grek harflari", f"{g}  {n}", t) for g, n, t in GREEK_LOWER]
    d += [("Grek harflari", f"{g}  {n} (bosh harf)", t) for g, n, t in GREEK_UPPER]
    d += [("Lotin harflari", "a", "a"), ("Lotin harflari", "x", "x"), ("Lotin harflari", "y", "y"),
          ("Lotin harflari", "A (bosh harf)", "A"), ("Lotin harflari", "X (bosh harf)", "X")]
    return d


def dictionary_categories():
    cats = []
    for c, _n, _l in math_dictionary():
        if c not in cats:
            cats.append(c)
    return cats + ["O'zbek harflari (Gemini)"]
