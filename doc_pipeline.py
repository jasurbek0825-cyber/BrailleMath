"""Ko'p sahifali hujjatni (PDF, bitta rasm yoki rasmlar papkasi) Brayl .brf fayliga o'girish.

Oqim:
  1. PDF sahifalari rasmga aylantiriladi (PyMuPDF, bo'lmasa pdftoppm).
  2. Har sahifa Gemini'ga yuboriladi; javob matn va formula bloklari ro'yxati (JSON).
  3. Matn bloklari o'zbek Brayl alifbosi bo'yicha (braille_letters.json) kodlanadi.
  4. Formula bloklari Nemeth Brayl'ga (BrailleEngine / MathCAT) o'giriladi.
  5. Qatorlarga bo'linadi va .brf (+ .txt, hisobot) yoziladi.

Har sahifa natijasi <chiqish>.progress.json faylida saqlanadi: so'rov limiti
tugasa yoki uzilsa, qayta ishga tushirilganda tayyor sahifalar qayta so'ralmaydi.

Ishlatish (CLI):
  set GEMINI_API_KEY=...
  python doc_pipeline.py kitob.pdf -o natija\\kitob.brf
"""
import glob
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from braille_core import (
    BRAILLE_SPACE,
    BrailleEngine,
    EngineError,
    build_brf,
    build_unicode_txt,
    load_letters,
    wrap_cells,
)

# formula_ocr.py bilan bir xil. formula_ocr tkinter'ni import qiladi, shuning uchun nusxa olingan.
GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")

PAGE_PROMPT = (
    "This image is one page of a document (mostly Uzbek; Latin or Cyrillic script; "
    "it may contain mathematical formulas).\n"
    "Return ONLY a JSON object, with no markdown and no commentary, in this form:\n"
    '{"blocks": [{"type": "text", "content": "..."}, {"type": "math", "latex": "..."}]}\n'
    "Rules:\n"
    "- Keep the reading order of the page (top to bottom, left to right).\n"
    "- \"text\" blocks: transcribe the words exactly as printed, including apostrophes in o', g' "
    "and letters such as ў, қ, ҳ, ғ. Do not translate, correct or summarize. "
    "One paragraph = one block.\n"
    "- \"math\" blocks: each formula as LaTeX with standard commands (\\frac, \\int, \\sqrt, \\leq), "
    "without $ signs. Transcribe exactly, do not simplify or solve. "
    "Never put formulas inside text blocks.\n"
    "- Figures or diagrams: a text block such as \"[Rasm: short description]\".\n"
    "- Omit page numbers and running headers only if they are clearly page furniture.\n"
    "- If the page is blank, return {\"blocks\": []}."
)

# Tinish belgilari (UEB asosida). Mutaxassis tekshirishi kerak.
NUMBER_SIGN = "⠼"      # ⠼
CAPITAL_SIGN = "⠠"     # ⠠
DECIMAL_POINT = "⠨"    # ⠨
UNKNOWN_CELL = "⠿"     # ⠿  (noma'lum belgi o'rni, hisobotda ko'rsatiladi)
PUNCT = {
    ",": "⠂", ";": "⠆", ":": "⠒", ".": "⠲", "!": "⠖",
    "?": "⠦", "-": "⠤", "—": "⠤⠤", "–": "⠤",
    "(": "⠐⠣", ")": "⠐⠜",
}
APOSTROPHE_VARIANTS = dict.fromkeys(map(ord, "‘’ʻʼ`´"), "'")
DIGIT_LETTER = dict(zip("1234567890", "abcdefghij"))
MATH_RE = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)


LATEX_HINT = re.compile(r"\\[a-zA-Z]+|\^|_\{|\{|\}")


def looks_like_latex(s):
    return bool(LATEX_HINT.search(s))


OP_ONLY = re.compile(r"^[0-9.,()=+\-*/<>\u2264\u2265\u00b1]+$")


def split_latex_runs(text):
    """Matn ichidagi LaTeX so'zlar guruhini (masalan \\frac{1}{2}, a^2, x^2\\,dx) ajratadi.
    Oddiy o'zbekcha so'zlar matn bo'lib qoladi. Qaytaradi: [("text"|"math", qiymat)]."""
    words = list(re.finditer(r"\S+", text))
    strong = [bool(LATEX_HINT.search(m.group())) or any(c in m.group() for c in "=<>\u2264\u2265+") for m in words]
    neutral = [bool(OP_ONLY.match(m.group()) or re.fullmatch(r"[a-zA-Z]", m.group())) for m in words]
    mark = list(strong)
    # sof raqam/operatorlar faqat kuchli belgiga yonma-yon bo'lsa formulaga qo'shiladi
    for _ in range(2):
        for i in range(len(words)):
            if not mark[i] and neutral[i]:
                if (i > 0 and mark[i - 1]) or (i + 1 < len(words) and mark[i + 1]):
                    mark[i] = True
    parts, pos, i = [], 0, 0
    while i < len(words):
        if not mark[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(words) and mark[j + 1]:
            j += 1
        start, end = words[i].start(), words[j].end()
        if start > pos:
            parts.append(("text", text[pos:start]))
        parts.append(("math", text[start:end]))
        pos = end
        i = j + 1
    if pos < len(text):
        parts.append(("text", text[pos:]))
    return parts


def split_inline_math(text):
    """Matn ichidagi $...$ / \\(...\\) formulalarni ajratadi. Qaytaradi: [("text"|"math", qiymat)]."""
    parts, pos = [], 0
    for m in MATH_RE.finditer(text):
        if m.start() > pos:
            parts.append(("text", text[pos:m.start()]))
        latex = next(g for g in m.groups() if g is not None).strip()
        if latex:
            parts.append(("math", latex))
        pos = m.end()
    if pos < len(text):
        parts.append(("text", text[pos:]))
    return parts


class PageError(Exception):
    """Bitta sahifa o'qilmadi (keyingi sahifalar davom etadi)."""


class FatalError(Exception):
    """Butun jarayonni to'xtatish kerak (masalan, API kaliti noto'g'ri)."""


def error_kind(e):
    low = str(e).lower()
    # kalit yoki ruxsat xatosi: jarayonni to'xtatish kerak
    if any(x in low for x in ("api key", "api_key", "permission_denied", "401", "403", "invalid argument")):
        return "fatal"
    # limit: keyingi modelga o'tish
    if any(x in low for x in ("429", "quota", "resource_exhausted", "404", "is not found")):
        return "next"
    # vaqtinchalik tarmoq yoki server xatolari: qayta urinish (ulanish uzilishi ham shu yerga kiradi)
    return "retry"


def gemini_caller(api_key):
    """Haqiqiy Gemini chaqiruvi: call(image_path, model) -> matn."""
    from google import genai
    from PIL import Image

    client = genai.Client(api_key=api_key)

    def call(path, model, prompt=PAGE_PROMPT):
        paths = path if isinstance(path, (list, tuple)) else [path]
        parts = []
        for pth in paths:
            img = Image.open(pth).convert("RGB")
            img.thumbnail((2000, 2000))
            parts.append(img)
        chat = client.chats.create(model=model)
        resp = chat.send_message(parts + [prompt])
        return resp.text or ""

    return call


BATCH_PROMPT = (
    "The images are consecutive pages of one document, numbered 1..N in the order given. "
    "For EACH image, return its content. Return ONLY a JSON object, no markdown:\n"
    '{"pages": [{"index": 1, "blocks": [{"type": "text", "content": "..."}, {"type": "math", "latex": "..."}]}, ...]}\n'
    "Apply the same rules to every page: keep reading order; transcribe text exactly "
    "(apostrophes in o', g', letters like \u045e, \u049b, \u04b3, \u0493); formulas only in math blocks "
    "as LaTeX without $ signs, never simplified; figures as text blocks '[Rasm: ...]'. "
    "Every index from 1 to N must appear once."
)


def parse_page_json(text):
    """Model javobidan bloklar ro'yxatini ajratadi."""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    s, e = t.find("{"), t.rfind("}")
    if s < 0 or e <= s:
        raise PageError("Javobda JSON topilmadi")
    try:
        data = json.loads(t[s:e + 1])
    except json.JSONDecodeError as ex:
        raise PageError(f"JSON buzilgan: {ex.msg}")
    return blocks_from_obj(data)


def parse_batch_json(text, n):
    """Ko'p sahifali javob: {index: bloklar} lug'ati. Yetishmagan sahifalar lug'atga kirmaydi."""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    s, e = t.find("{"), t.rfind("}")
    if s < 0 or e <= s:
        raise PageError("Javobda JSON topilmadi")
    try:
        data = json.loads(t[s:e + 1])
    except json.JSONDecodeError as ex:
        raise PageError(f"JSON buzilgan: {ex.msg}")
    out = {}
    for item in data.get("pages", []) or []:
        try:
            idx = int(item.get("index"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 1 <= idx <= n:
            try:
                out[idx] = blocks_from_obj(item)
            except PageError:
                pass
    return out


def blocks_from_obj(data):
    blocks = data.get("blocks")
    if not isinstance(blocks, list):
        raise PageError("'blocks' ro'yxati yo'q")
    out = []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "math":
            latex = str(b.get("latex", "")).strip()
            if latex:
                out.append({"type": "math", "value": latex})
        else:
            content = str(b.get("content", "")).strip()
            if content:
                out.append({"type": "text", "value": content})
    return out


# Formula belgilari bor matnni shubhali deb hisoblaymiz (bunday sahifa Gemini orqali o'tadi)
MATH_HINT = re.compile(r"[=^_{}\\∫∑√∂∞≤≥≠±×÷²³¹⁰⁴⁵⁶⁷⁸⁹ⁿ]|[A-Za-z]\s*[+\-*/]\s*[A-Za-z0-9]|\d\s*[+\-*/]\s*[A-Za-z]")


def _page_texts(source):
    """PDF sahifalari matnini ro'yxat qilib qaytaradi. Avval PyMuPDF, bo'lmasa pypdf."""
    try:
        import pymupdf as fitz  # PyMuPDF (yangi nom)
    except ImportError:
        try:
            import fitz  # PyMuPDF (eski nom)
        except ImportError:
            fitz = None
    if fitz is not None:
        with fitz.open(source) as doc:
            return [page.get_text("text") for page in doc]
    try:
        import pypdf
    except ImportError:
        return None
    reader = pypdf.PdfReader(source)
    return [(page.extract_text() or "") for page in reader.pages]


def pdf_text_pages(source):
    """Matn qatlami bor va formulasi yo'q PDF sahifalarining matnini qaytaradi: {sahifa_no: matn}.
    Skanerlangan, qisqa yoki formulali sahifalar kiritilmaydi, ular Gemini orqali o'qiladi."""
    if not source.lower().endswith(".pdf"):
        return {}
    try:
        texts = _page_texts(source)
    except Exception:
        return {}
    if not texts:
        return {}
    out = {}
    for i, text in enumerate(texts, 1):
        text = text.strip()
        if len(text) < 40 or MATH_HINT.search(text):
            continue
        out[i] = text
    return out


def text_to_blocks(text):
    """Sahifa matnini xuddi Gemini javobidagi kabi matn bloklariga aylantiradi."""
    paras = [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    return [{"type": "text", "value": p} for p in paras if p]


def render_source(source, out_dir, dpi=300):
    """Manbani sahifa rasmlari ro'yxatiga aylantiradi. Qaytaradi: [yo'l, ...]."""
    if os.path.isdir(source):
        files = [os.path.join(source, f) for f in os.listdir(source)
                 if f.lower().endswith(IMAGE_EXTS)]
        return sorted(files, key=natural_key)
    if source.lower().endswith(IMAGE_EXTS):
        return [source]
    if not source.lower().endswith(".pdf"):
        raise RuntimeError("Qo'llab-quvvatlanadigan format: PDF, rasm yoki rasmlar papkasi")
    try:
        import pymupdf as fitz  # PyMuPDF (yangi nom)
    except ImportError:
        try:
            import fitz  # PyMuPDF (eski nom)
        except ImportError:
            fitz = None
    if fitz is not None:
        paths = []
        with fitz.open(source) as doc:
            for i, page in enumerate(doc, 1):
                p = os.path.join(out_dir, f"page_{i:04d}.png")
                page.get_pixmap(dpi=dpi).save(p)
                paths.append(p)
        return paths
    exe = shutil.which("pdftoppm")
    if not exe:
        raise RuntimeError("PDF o'qish uchun PyMuPDF (pip install pymupdf) yoki pdftoppm kerak")
    prefix = os.path.join(out_dir, "page")
    subprocess.run([exe, "-r", str(dpi), "-png", source, prefix],
                   check=True, capture_output=True, timeout=900)
    return sorted(glob.glob(prefix + "-*.png"), key=natural_key)


def natural_key(path):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", path)]


def source_fingerprint(source, page_paths):
    h = hashlib.sha256()
    if os.path.isfile(source):
        with open(source, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    else:
        for p in page_paths:
            h.update(os.path.basename(p).encode("utf-8"))
            h.update(str(os.path.getsize(p)).encode())
    return h.hexdigest()


class TextEncoder:
    """Lotin/o'zbek matnini Brayl katakchalariga aylantiradi (braille_letters.json asosida)."""

    def __init__(self, letters=None):
        letters = load_letters() if letters is None else letters
        self.entries = {}   # harf -> (katak yoki None, tasdiqlanmagan?)
        for h in letters:
            key = h.get("harf")
            if not key:
                continue
            if h.get("unicode") is None:
                self.entries[key] = (None, False)           # ZIDDIYATLI: hal qilinmagan
            else:
                self.entries[key] = (h["unicode"], h.get("holat") != "xalqaro")
        self.keys = sorted(self.entries, key=len, reverse=True)

    def encode(self, text):
        """Qaytaradi: (brayl_matni, noma'lum_belgilar_set, tasdiqlanmagan_hitlar, hal_qilinmagan_set)."""
        text = text.translate(APOSTROPHE_VARIANTS).replace("\n", " ")
        low = text.lower()
        out, unknown, unverified, unresolved = [], set(), 0, set()
        i, n, in_num = 0, len(text), False
        while i < n:
            ch = text[i]
            if "0" <= ch <= "9":
                if not in_num:
                    out.append(NUMBER_SIGN)
                    in_num = True
                cell = self.entries.get(DIGIT_LETTER[ch], (None, False))[0]
                out.append(cell or UNKNOWN_CELL)
                i += 1
                continue
            if in_num and ch in ".," and i + 1 < n and "0" <= text[i + 1] <= "9":
                out.append(DECIMAL_POINT)
                i += 1
                continue
            in_num = False
            if ch.isspace():
                out.append(BRAILLE_SPACE)
                i += 1
                continue
            if 0x2800 <= ord(ch) <= 0x28FF:      # manbada tayyor Brayl katakchasi
                out.append(ch)
                i += 1
                continue
            matched = False
            for k in self.keys:
                if low.startswith(k, i):
                    cell, pending = self.entries[k]
                    if cell is None:
                        unresolved.add(k)
                        out.append(UNKNOWN_CELL)
                    else:
                        if ch.isupper():
                            out.append(CAPITAL_SIGN)
                        out.append(cell)
                        if pending:
                            unverified += 1
                    i += len(k)
                    matched = True
                    break
            if matched:
                continue
            if ch in PUNCT:
                out.append(PUNCT[ch])
            else:
                unknown.add(ch)
                out.append(UNKNOWN_CELL)
            i += 1
        return "".join(out), unknown, unverified, unresolved


def latex_png(latex, path):
    """LaTeX formulani matplotlib mathtext bilan PNG rasmga aylantiradi. Muvaffaqiyatsiz bo'lsa False."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig = plt.figure(figsize=(0.1, 0.1))
        fig.text(0, 0, "$" + re.sub(r"\\(le|ge)(?![a-zA-Z])", lambda m: "\\" + m.group(1) + "q", latex) + "$", fontsize=16)
        fig.savefig(path, dpi=150, bbox_inches="tight", pad_inches=0.05)
        plt.close(fig)
        return True
    except Exception:  # noqa
        return False


def write_review(res, path, page_paths, images=True):
    """Tekshirish uchun Word fayl: sahifa rasmi, PDF'dan o'qilgan matn (o'zgartirilmagan) va Brayl."""
    from docx import Document
    from docx.shared import Pt, Inches

    from docx.enum.section import WD_ORIENT
    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Inches(11), Inches(8.5)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Inches(0.6))
    doc.add_heading("Brayl natijasini tekshirish", level=1)
    for line in res.report().splitlines():
        doc.add_paragraph(line)
    doc.add_paragraph(
        "\"Manba\" ustuni PDF'dan o'qilgan matn: u o'zgartirilmagan. \"Brayl\" ustuni shu matnning "
        "Unicode Brayl ko'rinishi. Brayl belgilarini ko'rish uchun Segoe UI Symbol shrifti kerak.")

    rows = sorted(res.review, key=lambda r: r["page"])
    tmp_imgs = []
    for no in sorted({r["page"] for r in rows}):
        doc.add_heading(f"{no}-sahifa", level=2)
        if images and 1 <= no <= len(page_paths):
            from PIL import Image
            img = Image.open(page_paths[no - 1]).convert("RGB")
            img.thumbnail((1400, 1400))
            tmp = page_paths[no - 1] + ".review.jpg"
            img.save(tmp, "JPEG", quality=85)
            tmp_imgs.append(tmp)
            doc.add_picture(tmp, width=Inches(5.5))
        table = doc.add_table(rows=1, cols=4)
        table.style = "Table Grid"
        for cell, title in zip(table.rows[0].cells, ["Tur", "Manba (PDF'dan)", "Brayl", "Izoh"]):
            cell.text = title
            for p in cell.paragraphs:
                for run in p.runs:
                    run.bold = True
        for r in (x for x in rows if x["page"] == no):
            cells = table.add_row().cells
            cells[0].text = r["kind"]
            cells[1].text = r["source"]
            if r["kind"] == "formula" and images:
                img_path = os.path.join(os.path.dirname(os.path.abspath(path)), f"_f_{id(r)}.png")
                if latex_png(r["source"], img_path):
                    cells[1].paragraphs[0].add_run().add_picture(img_path, width=Inches(2.6))
                    tmp_imgs.append(img_path)
            cells[2].text = r["braille"]
            for p in cells[2].paragraphs:
                for run in p.runs:
                    run.font.name = "Segoe UI Symbol"
                    run.font.size = Pt(12)
            cells[3].text = r["note"]
    widths = [0.9, 3.7, 3.7, 1.5]
    for t in doc.tables:
        t.autofit = False
        for j, col in enumerate(t.columns):
            col.width = Inches(widths[j])
        for row in t.rows:
            for j, c in enumerate(row.cells):
                c.width = Inches(widths[j])
    doc.save(path)
    for t in tmp_imgs:
        try:
            os.remove(t)
        except OSError:
            pass


class Result:
    def __init__(self):
        self.review = []           # tekshirish uchun qatorlar
        self.lines = []
        self.warnings = []
        self.failed_pages = []     # [(sahifa, sabab)]
        self.unknown_chars = set()
        self.unresolved = set()
        self.unverified_hits = 0
        self.math_total = 0
        self.math_failed = []      # [(sahifa, latex, sabab)]
        self.pages_total = 0
        self.pages_ok = 0
        self.brf = ""
        self.unicode_txt = ""

    def report(self):
        lines = [f"Sahifalar: {self.pages_ok}/{self.pages_total} tayyor",
                 f"Formulalar: {self.math_total} ta, xato: {len(self.math_failed)}"]
        if self.failed_pages:
            lines.append("Qayta ishlanmagan sahifalar (dasturni qayta ishga tushiring):")
            lines += [f"  - {p}-sahifa: {why}" for p, why in self.failed_pages]
        if self.math_failed:
            lines.append("Brayl'ga o'girilmagan formulalar (qo'lda tekshiring):")
            lines += [f"  - {p}-sahifa: {latex}  ({why})" for p, latex, why in self.math_failed]
        if self.unresolved:
            lines.append("Hal qilinmagan harflar (mutaxassis tanlasin): " + ", ".join(sorted(self.unresolved)))
        if self.unknown_chars:
            lines.append("Brayl alifbosida yo'q belgilar: " + " ".join(sorted(self.unknown_chars)))
        if self.unverified_hits:
            lines.append(f"Tasdiqlanmagan harf belgilari ishlatildi: {self.unverified_hits} marta")
        lines += self.warnings
        return "\n".join(lines) + "\n"


class DocConverter:
    def __init__(self, call, engine=None, letters=None, models=None, cell_width=40,
                 lines_per_page=25, delay=0.0, sleep=time.sleep, on_progress=None,
                 review_path=None, review_images=True, raw_dir=None, workers=4, batch=1):
        self.raw_dir = raw_dir                # model xom javoblari saqlanadigan papka
        self.review_path = review_path        # tekshirish .docx yo'li (None bo'lsa yaratilmaydi)
        self.review_images = review_images
        self.call = call                      # call(image_path yoki [paths], model, prompt=...) -> matn
        self.engine = engine                  # BrailleEngine yoki None
        self.encoder = TextEncoder(letters)
        self.models = list(models or GEMINI_MODELS)
        self.cell_width = cell_width
        self.lines_per_page = lines_per_page
        self.delay = delay
        self.sleep = sleep
        self.on_progress = on_progress or (lambda *a: None)
        self.workers = max(1, int(workers))   # bir vaqtdagi so'rovlar soni
        self.batch = max(1, int(batch))       # bitta so'rovdagi sahifalar soni
        self._lock = threading.Lock()

    # ---------------------------------------------------------- qayta urinish mantiqi
    def _attempt(self, fn):
        """fn(model) -> (bloklar, xom_matn). Xatolarda qayta urinadi yoki modelni almashtiradi."""
        last = None
        for model in self.models:
            for attempt in range(3):
                try:
                    return fn(model)
                except PageError as e:
                    last = e
                    if attempt < 2:
                        self.sleep(2)
                except FatalError:
                    raise
                except Exception as e:  # noqa: BLE001  (tarmoq/API xatolari)
                    last = e
                    kind = error_kind(e)
                    if kind == "fatal":
                        raise FatalError(str(e)[:300])
                    if kind == "next":
                        break
                    if attempt < 2:
                        self.sleep(3 * (attempt + 1))
        raise PageError(str(last)[:300])

    def read_page(self, image_path):
        def fn(model):
            raw = self.call(image_path, model) or ""
            return parse_page_json(raw), raw
        return self._attempt(fn)

    def read_batch(self, paths):
        """Bir so'rovda bir nechta sahifa. Qaytaradi: {index(1..N): bloklar}, xom matn."""
        def fn(model):
            raw = self.call(list(paths), model, BATCH_PROMPT) or ""
            return parse_batch_json(raw, len(paths)), raw
        return self._attempt(fn)

    # ---------------------------------------------------------- parallel o'qish
    def _store(self, cache, cache_path, fp, no, blocks, raw):
        with self._lock:
            cache[str(no)] = blocks
            if self.raw_dir and raw is not None:
                os.makedirs(self.raw_dir, exist_ok=True)
                with open(os.path.join(self.raw_dir, f"sahifa_{no:03d}.txt"), "w", encoding="utf-8") as f:
                    f.write(raw)
            self._save_cache(cache_path, fp, cache)

    def _fetch_group(self, group, cache, cache_path, fp, failed, total):
        """group: [(sahifa_no, rasm_yo'li), ...]. Xatolarni failed ga yozadi."""
        done = {}
        if len(group) > 1:
            try:
                got, raw = self.read_batch([pth for _, pth in group])
                for i, (no, _) in enumerate(group, 1):
                    if i in got:
                        self._store(cache, cache_path, fp, no, got[i], raw)
                        done[no] = True
            except PageError:
                pass   # yakka o'qishga o'tadi
        for no, pth in group:
            if no in done:
                continue
            try:
                blocks, raw = self.read_page(pth)
                self._store(cache, cache_path, fp, no, blocks, raw)
            except PageError as e:
                with self._lock:
                    failed[no] = str(e)
        return [no for no, _ in group]

    def _fetch_missing(self, page_paths, cache, cache_path, fp, failed):
        missing = [(i, pth) for i, pth in enumerate(page_paths, 1) if str(i) not in cache]
        if not missing:
            return
        groups = [missing[k:k + self.batch] for k in range(0, len(missing), self.batch)]
        total = len(page_paths)
        finished = 0
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            futures = {ex.submit(self._fetch_group, g, cache, cache_path, fp, failed, total): g for g in groups}
            for fut in as_completed(futures):
                nums = fut.result()
                finished += len(nums)
                self.on_progress(finished, len(missing), f"{', '.join(str(n) for n in nums)}-sahifa tayyor")

    # ---------------------------------------------------------- asosiy oqim
    def run(self, source, cache_path=None, pdf_dpi=200):
        tmp = tempfile.mkdtemp(prefix="brf_pages_")
        try:
            page_paths = render_source(source, tmp, dpi=pdf_dpi)
            if not page_paths:
                raise RuntimeError("Manbada sahifa topilmadi")
            fp = source_fingerprint(source, page_paths)
            cache = self._load_cache(cache_path, fp)
            direct = pdf_text_pages(source)
            direct = {no: t for no, t in direct.items() if no <= len(page_paths)}
            for no, text in direct.items():
                if str(no) not in cache:
                    cache[str(no)] = text_to_blocks(text)

            res = Result()
            res.pages_total = len(page_paths)
            if direct:
                res.warnings.append(f"{len(direct)} sahifa matn qatlamidan olindi (Gemini ishlatilmadi)")
            math_items = []   # (sahifa, latex)
            page_parts = []   # [(sahifa, [("text"|"math", qiymat_yoki_indeks)])]

            failed = {}
            self._fetch_missing(page_paths, cache, cache_path, fp, failed)

            for no in range(1, len(page_paths) + 1):
                key = str(no)
                if key not in cache:
                    why = failed.get(no, "O'qilmadi")
                    res.failed_pages.append((no, why))
                    res.review.append({"page": no, "kind": "xato", "source": "",
                                       "braille": "", "note": f"O'qilmadi: {why}"})
                    continue
                blocks = cache[key]
                res.pages_ok += 1
                parts = []
                for b in blocks:
                    if b["type"] == "math":
                        pieces = [("math", b["value"])]
                    else:
                        pieces = []
                        for kind0, val0 in split_inline_math(b["value"]):
                            if kind0 == "math":
                                pieces.append(("math", val0))
                                continue
                            for kind1, val1 in split_latex_runs(val0):
                                if kind1 == "math":
                                    res.warnings.append(f"{no}-sahifa: matn ichidagi \"{val1}\" formula deb olindi (tekshiring)")
                                pieces.append((kind1, val1))
                    for kind, val in pieces:
                        if kind == "math":
                            math_items.append((no, val))
                            parts.append(("math", len(math_items) - 1))
                        elif val.strip():
                            parts.append(("text", val))
                page_parts.append((no, parts))

            braille_math = self._convert_math(math_items, res)

            paragraphs = []
            for no, parts in page_parts:
                for kind, val in parts:
                    if kind == "math":
                        br = braille_math[val]
                        ok = br != UNKNOWN_CELL
                        paragraphs.append(br)
                        res.review.append({
                            "page": no, "kind": "formula", "source": math_items[val][1],
                            "braille": br if ok else "",
                            "note": "" if ok else "Brayl'ga o'girilmadi (qo'lda tekshiring)"})
                    else:
                        cells, unknown, unverified, unresolved = self.encoder.encode(val)
                        res.unknown_chars |= unknown
                        res.unresolved |= unresolved
                        res.unverified_hits += unverified
                        paragraphs.append(cells)
                        notes = []
                        if unknown:
                            notes.append("noma'lum belgi: " + " ".join(sorted(unknown)))
                        if unresolved:
                            notes.append("hal qilinmagan: " + ", ".join(sorted(unresolved)))
                        if unverified:
                            notes.append(f"tasdiqlanmagan harf: {unverified} ta")
                        res.review.append({"page": no, "kind": "matn", "source": val,
                                           "braille": cells, "note": "; ".join(notes)})

            text = "\n\n".join(p for p in paragraphs if p)
            lines, warns = wrap_cells(text, self.cell_width)
            res.warnings += warns
            res.lines = lines
            res.brf = build_brf(lines, self.lines_per_page)
            res.unicode_txt = build_unicode_txt(lines)
            if self.review_path:
                try:
                    write_review(res, self.review_path, page_paths, self.review_images)
                except ImportError:
                    res.warnings.append("python-docx o'rnatilmagan: tekshirish fayli yaratilmadi "
                                        "(.venv\\Scripts\\pip install python-docx)")
            return res
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _convert_math(self, items, res):
        """Formulalarni Nemeth Brayl'ga o'giradi. Xato bo'lsa, o'rniga noma'lum belgi qo'yiladi."""
        res.math_total = len(items)
        out = [UNKNOWN_CELL] * len(items)
        if not items:
            return out
        if self.engine is None:
            res.math_failed = [(p, l, "Brayl dvigateli yo'q") for p, l in items]
            res.warnings.append("Brayl dvigateli (MathCAT) ishlamadi: formulalar belgilanmadi")
            return out
        CHUNK = 50
        for start in range(0, len(items), CHUNK):
            chunk = items[start:start + CHUNK]
            try:
                results = self.engine.convert([latex for _, latex in chunk])
            except EngineError as e:
                for p, latex in chunk:
                    res.math_failed.append((p, latex, str(e)[:120]))
                continue
            for j, ((p, latex), r) in enumerate(zip(chunk, results)):
                if r.get("ok") and r.get("braille"):
                    out[start + j] = r["braille"]
                else:
                    res.math_failed.append((p, latex, str(r.get("error", "noma'lum"))[:120]))
        return out

    # ---------------------------------------------------------- kesh
    @staticmethod
    def _load_cache(path, fp):
        if not path or not os.path.isfile(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:  # noqa
            return {}
        if data.get("fingerprint") != fp:
            return {}
        return data.get("pages", {})

    @staticmethod
    def _save_cache(path, fp, pages):
        if not path:
            return
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"fingerprint": fp, "pages": pages}, f, ensure_ascii=False)
        os.replace(tmp, path)


def convert_file(source, out_path, api_key, engine=None, on_progress=None, review_images=True, **kw):
    """Bitta chaqiruv: manbani .brf (va .txt, hisobot, tekshirish .docx) ga o'giradi. Qaytaradi: Result."""
    base, _ = os.path.splitext(out_path)
    os.makedirs(os.path.dirname(os.path.abspath(base)), exist_ok=True)
    conv = DocConverter(gemini_caller(api_key), engine=engine, on_progress=on_progress,
                        review_path=base + "_tekshirish.docx", review_images=review_images, **kw)
    res = conv.run(source, cache_path=base + ".progress.json")
    with open(base + ".brf", "w", encoding="ascii", newline="") as f:
        f.write(res.brf)
    with open(base + ".txt", "w", encoding="utf-8") as f:
        f.write(res.unicode_txt)
    with open(base + "_hisobot.txt", "w", encoding="utf-8") as f:
        f.write(res.report())
    if not res.failed_pages and os.path.isfile(base + ".progress.json"):
        os.remove(base + ".progress.json")
    return res


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="PDF/rasm -> Brayl .brf")
    ap.add_argument("source", help="PDF fayl, rasm yoki rasmlar papkasi")
    ap.add_argument("-o", "--out", required=True, help="chiqish .brf fayl yo'li")
    ap.add_argument("--width", type=int, default=40, help="qator kengligi (katak)")
    ap.add_argument("--lines", type=int, default=25, help="sahifadagi qatorlar soni")
    ap.add_argument("--delay", type=float, default=2.0, help="sahifalar orasidagi kutish (soniya)")
    ap.add_argument("--no-images", action="store_true", help="tekshirish faylida sahifa rasmlarini qo'ymaslik")
    args = ap.parse_args(argv)

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY muhit o'zgaruvchisi o'rnatilmagan")

    engine = BrailleEngine({})
    ok, msg = engine.detect()
    print("Brayl dvigateli:", msg)

    start = time.time()

    def progress(done, total, msg):
        pct = 100.0 * done / total if total else 100.0
        filled = int(pct // 5)
        bar = "#" * filled + "-" * (20 - filled)
        elapsed = time.time() - start
        eta = elapsed / done * (total - done) if done else 0
        print(f"[{bar}] {pct:5.1f}%  {msg}  (qolgan: ~{eta / 60:.1f} daq)", flush=True)

    res = convert_file(args.source, args.out, api_key,
                       engine=engine if ok else None, on_progress=progress,
                       cell_width=args.width, lines_per_page=args.lines, delay=args.delay,
                       review_images=not args.no_images)
    print(res.report())


if __name__ == "__main__":
    main()