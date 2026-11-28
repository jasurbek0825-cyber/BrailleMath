"""
braille_worker.py: LaTeX -> Nemeth Brayl (MathCAT orqali).

DIQQAT: bu fayl 32-bitli Python 3.11 bilan ishlaydi (MathCAT moduli shunday yig'ilgan).
Asosiy dastur uni o'zi ishga tushiradi, qo'lda ishga tushirish shart emas.

Qo'lda tekshirish:
    py -3.11-32 braille_worker.py --ping mathcat2
"""
import json
import os
import sys

MARK = "@@RESULT@@"


def out(obj):
    data = (MARK + json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    sys.stdout.buffer.write(b"\n" + data)
    sys.stdout.buffer.flush()


def find_pyd_dir(root):
    for dp, _dirs, files in os.walk(root):
        for f in files:
            if f.lower().startswith("libmathcat_py") and f.lower().endswith(".pyd"):
                return dp
    return None


def main():
    args = [a for a in sys.argv[1:] if a != "--ping"]
    ping = "--ping" in sys.argv[1:]
    if not args:
        out({"ok": False, "error": "MathCAT papkasi ko'rsatilmagan"})
        return
    root = os.path.abspath(args[0])
    mdir = find_pyd_dir(root)
    if mdir is None:
        out({"ok": False, "error": "libmathcat_py.pyd topilmadi: " + root})
        return
    sys.path.insert(0, mdir)
    try:
        import libmathcat_py as mc
    except Exception as e:  # noqa
        out({"ok": False, "error": f"MathCAT import xatosi: {type(e).__name__}: {e}"})
        return
    try:
        mc.SetRulesDir(os.path.join(mdir, "Rules"))
        mc.SetPreference("BrailleCode", "Nemeth")
        try:
            mc.SetPreference("BrailleNavHighlight", "Off")
        except Exception:  # noqa
            pass
    except Exception as e:  # noqa
        out({"ok": False, "error": f"MathCAT sozlash xatosi: {type(e).__name__}: {e}"})
        return

    try:
        version = mc.GetVersion()
    except Exception:  # noqa
        version = "?"
    if ping:
        out({"ok": True, "version": str(version), "python": sys.version.split()[0],
             "bits": 64 if sys.maxsize > 2 ** 32 else 32})
        return

    try:
        import latex2mathml.converter as l2m
    except Exception as e:  # noqa
        out({"ok": False, "error": "latex2mathml yo'q (shu Python'ga o'rnating): " + str(e)})
        return

    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        items = data.get("items", [])
    except Exception as e:  # noqa
        out({"ok": False, "error": "kirish JSON xatosi: " + str(e)})
        return

    results = []
    for latex in items:
        try:
            mc.SetMathML(l2m.convert(latex))
            try:
                braille = mc.GetBraille("")
            except TypeError:
                braille = mc.GetBraille()
            results.append({"ok": True, "braille": braille})
        except Exception as e:  # noqa
            results.append({"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"})
    out({"ok": True, "version": str(version), "results": results})


if __name__ == "__main__":
    main()