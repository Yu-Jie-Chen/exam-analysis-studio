"""PDF typography regression tests. These are invented examples, independent of production data."""

import io
import sys
import unittest
from pathlib import Path
from xml.sax.saxutils import escape

import fitz
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(
    0, str(ROOT / "vendor" if (ROOT / "vendor/formula_pdf.py").exists() else ROOT)
)
import formula_pdf as math_pdf


class MathPDFTests(unittest.TestCase):
    def test_old_notation(self):
        cases = {
            "a＝4×10^10 m/s²": r"a=4\times 10^{10}\,\mathrm{m/s^{2}}",
            "at²/2＝Vyt/2＝V0t": r"\frac{at^{2}}{2}=\frac{V_{y}t}{2}=V_{0}t",
            "Vy＝2V0": r"V_{y}=2V_{0}",
            "vA0＝√(2gh)": r"v_{A0}=\sqrt{2gh}",
            "qvB＝mv²/R": r"qvB=\frac{mv^{2}}{R}",
            "T=5/50 s=0.10 s": r"T=\frac{5}{50}\,\mathrm{s}=0.10\,\mathrm{s}",
            "V1′＝√(2gR)/4": r"V_{1}^{\prime}=\frac{\sqrt{2gR}}{4}",
            "[1－(1/2)^(n＋1)]": r"\left[1−\left(\frac{1}{2}\right)^{n+1}\right]",
            "x车=1/2at²": r"x_{车}=\frac{1}{2}at^{2}",
            "36 km/h=10 m/s": r"36\,\mathrm{km/h}=10\,\mathrm{m/s}",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(list(math_pdf.runs(raw)), [(raw, expected)])
                self.assertGreater(math_pdf.typeset(expected).width, 0)

    def test_metadata(self):
        for s in (
            "第14(1)题",
            "5/8分 / 原来怎么答",
            "已核得分 54/100。",
            "2026-11-12",
            "03 / 05",
            "ACD",
            "第（2）问",
            "V1.0",
        ):
            self.assertEqual(list(math_pdf.runs(s)), [(s, None)], s)

    def test_native_pdf(self):
        buf = io.BytesIO()
        c = Canvas(buf, pagesize=(300, 250))
        style = ParagraphStyle("demo", fontName="Helvetica", fontSize=12, leading=17)
        f = math_pdf.paragraph(
            escape(r"$v_0<\frac{\sqrt{2gh}}{3}$") + "<br/>" + escape("at²/2=Vyt/2=V0t"),
            style,
        )
        _, height = f.wrap(250, 220)
        self.assertGreater(height, 34)
        self.assertEqual(len(f.rows), 2)
        f.drawOn(c, 10, 230 - height)
        c.showPage()
        c.save()
        with fitz.open(stream=buf.getvalue(), filetype="pdf") as doc:
            pg = doc[0]
            self.assertEqual(pg.get_images(), [])
            self.assertGreaterEqual(len(pg.get_drawings()), 4)
            chars = pg.get_text()
            self.assertNotRegex(chars, r"[$^_\\\ufffd]")
            spans = [
                s
                for b in pg.get_text("dict")["blocks"]
                for l in b["lines"]
                for s in l["spans"]
            ]
            self.assertTrue(any("STIX" in s["font"] for s in spans))
            self.assertGreater(len({round(s["origin"][1], 2) for s in spans}), 4)
            self.assertTrue(all(pg.rect.contains(s["bbox"]) for s in spans))

    def test_preserve_grouping_and_offline_html(self):
        tex = r"\frac{2g}{11}n-g"
        txt = r"\(" + tex + r"\)"
        self.assertEqual(list(math_pdf.runs(txt)), [(txt, tex)])
        self.assertIn("data:image/png;base64,", math_pdf.rich_html(txt))
        self.assertEqual("&lt;script&gt;", math_pdf.rich_html("<script>"))
        for item in (r"$\badcommand{x}$", r"\frac{1}{2}", r"$v_x"):
            with self.subTest(item=item), self.assertRaises(ValueError):
                math_pdf.rich_html(item)

    def test_summary_clips_only_trailing_prose(self):
        rows, clipped = math_pdf.summary_rows(
            "45° " + "word " * 30, 100, "Helvetica", 10, colors.black, 16, 2
        )
        self.assertTrue(clipped)
        self.assertTrue(rows[0][0].math)
        self.assertEqual(rows[-1][-1].value, "…")
        with self.assertRaises(ValueError):
            math_pdf.summary_rows(
                "word " * 30 + " $v_0$", 100, "Helvetica", 10, colors.black, 16, 2
            )

    def test_fixed_caption_no_split(self):
        lines = math_pdf.fixed_lines(
            "a=4×10^10 m/s²", 110, "Helvetica", 10, colors.black, 16
        )
        self.assertEqual(len(lines), 1)
        self.assertIsNotNone(lines[0][0].math)


if __name__ == "__main__":
    unittest.main()
