"""
mathcat (Nemeth) tekshiruvi.

Ishga tushirish:
    python check_mathcat.py                      (kutubxona allaqachon o'rnatilgan bo'lsa)
    python check_mathcat.py "C:\\yo'l\\mathcat"   (NVDA qo'shimchasi ochilgan papka)

Skript hech narsani o'zgartirmaydi, faqat nimalar borligini ko'rsatadi.
BUTUN chiqishni menga yuboring.
"""
import glob
import importlib
import os
import struct
import sys

SAMPLES = [
    r"x+\cos x-1=0",
    r"x^2",
    r"\frac{1}{2}",
    r"\sqrt{x}",
    r"\int_a^b f(x)\,dx",
    r"\sum_{n=1}^{\infty} a_n",
]

print("Python:", sys.version.split()[0], f"| {struct.calcsize('P') * 8}-bit |", sys.platform)

root = sys.argv[1] if len(sys.argv) > 1 else None
rules_dirs = []

if root:
    print("\nPapka:", root, "| mavjud:", os.path.isdir(root))
    pyds = glob.glob(os.path.join(root, "**", "libmathcat_py*"), recursive=True)
    print("libmathcat_py fayllari:")
    for p in pyds or ["  (topilmadi)"]:
        print("  ", p)
    for p in pyds:
        d = os.path.dirname(p)
        if d not in sys.path:
            sys.path.insert(0, d)
    rules_dirs = [p for p in glob.glob(os.path.join(root, "**", "Rules"), recursive=True)
                  if os.path.isdir(p)]
    print("Rules papkalari:")
    for p in rules_dirs or ["  (topilmadi)"]:
        print("  ", p, "|", sorted(os.listdir(p))[:6] if os.path.isdir(p) else "")

print("\n1) latex2mathml")
try:
    import latex2mathml.converter as l2m
    print("  OK")
except Exception as e:  # noqa
    l2m = None
    print("  yo'q:", e, "\n  o'rnatish: python -m pip install latex2mathml")

print("\n2) mathcat")
mc = None
for name in ("libmathcat_py", "libmathcat"):
    try:
        mc = importlib.import_module(name)
        print("  OK import", name, getattr(mc, "__file__", ""))
        print("  funksiyalar:", [n for n in dir(mc) if n[:1].isupper()][:25])
        break
    except Exception as e:  # noqa
        print(f"  yo'q {name}: {type(e).__name__}: {e}")

if mc is None or l2m is None:
    print("\nSinov o'tkazilmadi (yuqoridagi 'yo'q' qatorlarni hal qiling).")
    sys.exit(0)

print("\n3) Nemeth sinovi")
ok = False
for r in (rules_dirs or [None]):
    try:
        if r:
            mc.SetRulesDir(r)
        mc.SetPreference("BrailleCode", "Nemeth")
        ok = True
        print("  Rules:", r)
        break
    except Exception as e:  # noqa
        print("  sozlash xatosi:", r, type(e).__name__, e)
if not ok:
    sys.exit(0)

for s in SAMPLES:
    try:
        mc.SetMathML(l2m.convert(s))
        try:
            b = mc.GetBraille("")
        except TypeError:
            b = mc.GetBraille()
        print(f"  {s:28s} -> {b}")
    except Exception as e:  # noqa
        print(f"  {s:28s} -> XATO: {type(e).__name__}: {str(e)[:200]}")
