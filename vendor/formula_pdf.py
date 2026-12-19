"""Offline mathematics for ReportLab: parse STIX math once, place glyphs and rules as vectors.

Explicit $...$ takes precedence. The legacy reader is deliberately limited to short
school-science expressions. It never evaluates input or calls an external TeX process.
"""

from __future__ import annotations

import base64
import html
import io
import re
import threading
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable
from reportlab.platypus import Paragraph as PlainParagraph

_LOCK = threading.RLock()
_EXPLICIT = re.compile(
    r"\$\$(.+?)\$\$|\$([^$\n]+?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.DOTALL
)
_SUP = "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺ⁿ"
_SUB = "₀₁₂₃₄₅₆₇₈₉₋₊ₙₓᵧₐₘₖᵢₚₑ"
_CJK = r"[\u3400-\u9fff]"
_LABEL = r"(?:平均|相对|临界|追|总|初|末|共|气|车|人|箱|球|块|地|左|右|甲|乙|绳|合|物|近|远|前|后|弹|水|光|电)"
_PART = (
    r"(?:Ep,max|[vVxyaFfNtTmEsRLΔ]"
    + _LABEL
    + r"|[a-zA-Z0-9α-ωΑ-Ω"
    + _SUP
    + _SUB
    + r"√±∞π=＝＋→<>＞＜≠−－∝≤≥≈×÷·+\-/*^_{}()\[\]°′½∶]|(?<=\d)[.,](?=\d))"
)
_CANDIDATE = re.compile(_PART + r"+(?:[ \t]+" + _PART + r"+)*")
_UNIT = r"(?:m/s(?:²|\^2)?|T/s|km/h|N/C|m·s⁻²|kg|km|cm|mm|K|ms|mA|mV|Hz|m|s|V|J|T|N|Ω|W|A|C|g)"
_FUNCTION = re.compile(r"sin|cos|tan|cot|ln|log")
_OPS = re.compile(r"(≤|≥|≈|≠|[=<>+−×÷·±∝→∶])")


_TEX_OP = {
    "×": r"\times ",
    "÷": r"\div ",
    "·": r"\cdot ",
    "≤": r"\leq ",
    "≥": r"\geq ",
    "∝": r"\propto ",
    "≈": r"\approx ",
    "≠": r"\ne ",
    "±": r"\pm ",
    "→": r"\to ",
    "∶": ":",
}


def _indices(s):
    for source, target, op in (
        (_SUP, "0123456789-+n", "^"),
        (_SUB, "0123456789-+nxyamkipe", "_"),
    ):
        table = str.maketrans(source, target)
        s = re.sub(
            "[" + source + "]+",
            lambda m, op=op, table=table: op + "{" + m[0].translate(table) + "}",
            s,
        )
    s = re.sub(r"\^([−+-]?\d+|[a-zA-Z])", r"^{\1}", s)
    s = re.sub(r"Ep,max", r"E_{p,\\mathrm{max}}", s)
    s = re.sub(
        r"([dvt])(?:min|max)\b", lambda m: m[1] + r"_{\mathrm{" + m[0][1:] + "}}", s
    )
    s = re.sub(r"([vV])([xy])(\d*)", r"\1_{\2\3}", s)
    s = re.sub(r"(?<![qQ])([axtvV])(AB|[ABC])(\d*)", r"\1_{\2\3}", s)
    s = re.sub(r"(?<!\{)([A-Za-zα-ω])(\d+)", r"\1_{\2}", s)
    s = re.sub(r"([vVxyaFfNtTmEsRL])(" + _LABEL + r")", r"\1_{\2}", s)
    s = re.sub(r"([vV])_\{x\}_\{(\d+)\}", r"\1_{x\2}", s)
    s = re.sub(r"([vVF])n\b", r"\1_{n}", s)
    return (
        s.replace("′", r"^{\prime}")
        .replace("°", r"^{\circ}")
        .replace("½", r"\frac{1}{2}")
    )


def _expression(s, depth=0):
    if depth > 15:
        raise ValueError("公式嵌套过深")
    # Recurse into groups first, so a slash only consumes factors at its own depth.
    atoms = {}

    def save(tex, inner=None):
        key = chr(0xE000 + len(atoms))
        atoms[key] = (tex, inner)
        return key

    def expand(t, unwrap=False):
        if unwrap and t in atoms and atoms[t][1] is not None:
            return atoms[t][1]
        return "".join(atoms[c][0] if c in atoms else c for c in t)

    # Parse the outermost groups only. A nested group gets its own symbol table.
    out = []
    level = 0
    for i, ch in enumerate(s):
        if ch in "([":
            if not level:
                start = i
            level += 1
        elif ch in ")]":
            level -= 1
            if not level:
                inner = _expression(s[start + 1 : i], depth + 1)
                out.append(save(r"\left" + s[start] + inner + r"\right" + ch, inner))
        elif not level:
            out.append(ch)
        if level < 0:
            raise ValueError("公式括号不匹配：" + s)
    if level:
        raise ValueError("公式括号不匹配：" + s)
    s = "".join(out)
    s = re.sub(
        r"\^([\ue000-\uf8ff])", lambda m: save("^{" + expand(m[1], True) + "}"), s
    )
    s = _indices(s)
    s = re.sub(
        r"[_^]\{(?:[^{}]|\{[^{}]*\})*\}|\\frac\{1\}\{2\}", lambda m: save(m[0]), s
    )
    s = _FUNCTION.sub(lambda m: save("\\" + m[0] + " "), s)
    s = re.sub(
        r"√([\ue000-\uf8ff]|\d+(?:\.\d+)?|[a-zA-Zα-ω])",
        lambda m: save(r"\sqrt{" + expand(m[1], True) + "}"),
        s,
    )
    parts = _OPS.split(s)
    for i, t in enumerate(parts):
        if i % 2:
            parts[i] = _TEX_OP.get(t, t)
        elif "/" in t and all(t.split("/")):
            top, *bottom = t.split("/")
            val = expand(top, True)
            for v in bottom:
                val = r"\frac{" + val + "}{" + expand(v, True) + "}"
            parts[i] = val
        else:
            parts[i] = expand(t)
    return "".join(parts)


def legacy_tex(raw):
    """Turn an unambiguous legacy token into a MathText expression or leave it as prose."""
    s = raw.strip()
    if re.fullmatch(r"</?[A-Za-z][\w-]*>", s):
        return None
    if (
        not s
        or len(s) > 480
        or re.fullmatch(r"[0-9a-fA-F]{16,}", s)
        or s in ("-", "/", "+", "·", "_")
    ):
        return None
    if re.search(r"https?://|[_]{2,}|[A-Za-z_]+\.\w+", s) or re.fullmatch(
        r"\d{4}(?:-\d{1,2}){1,2}|\d+(?:\(\d+\))*|\(?\d+(?:\.\d+)?\)?|(?!(?:V[AB])$)[A-Z]{1,5}|(?!(?:dmin|vmin|vmax|tmin|tmax)$)[A-Za-z]{4,}",
        s,
    ):
        return None
    if re.match(r"^\d{8}-[a-z]+-", s) or re.fullmatch(r"[Vv]\d+\.\d+", s):
        return None
    if not re.search(
        r"[°=<>＝＋≠≤≥≈＞＜√×÷^_½πθΔ∝∶±"
        + _SUP
        + _SUB
        + r"]|[a-zA-Zα-ω]\d|\d\s+(?:cm|mm|kg|m|s|N|J|K|V|A|Ω|W|Hz)$|\d+[a-zA-Zα-ω]|[a-zA-Z0-9)]/[a-zA-Z0-9(]|[vVaFtfxy]"
        + _LABEL
        + r"|^[vV][xyABn]|Ep,max|(?:d|v|t)(?:min|max)|sin|cos|tan|[a-zA-Z0-9][+−-]\d",
        s,
    ):
        return None
    if re.fullmatch(r"\d+/\d+", s) and len(s) > 9:
        return None
    if re.fullmatch(r"[a-zA-Z]\d{3,}", s) or re.search(r"\d{4}-\d\d-\d\d", s):
        return None
    # Split at a unit before the next relation, keeping it outside any fraction.
    split = re.split(
        r"(?<=[\d)²³⁴⁵⁶⁷⁸⁹])\s+(" + _UNIT + r")\s*(?=[=＝＋+×－<>＜＞≤≥≈-])",
        s,
        maxsplit=1,
    )
    if len(split) == 3:
        return (
            (legacy_tex(split[0]) or split[0])
            + r"\,\mathrm{"
            + _indices(split[1])
            + "}"
            + (legacy_tex(split[2]) or split[2])
        )
    s = s.translate(str.maketrans("＝＋－-＞＜", "=+−−><"))
    # A unit immediately after a numerical result stays upright, including its exponent.
    unit = ""
    m = re.search(r"(?<=[\d)²³⁴⁵⁶⁷⁸⁹])\s*(" + _UNIT + r")$", s)
    if m and (
        m[0][0].isspace()
        or m[1] not in ("V", "g", "m", "T", "A", "N", "J", "C", "s", "W")
    ):
        unit = r"\,\mathrm{" + _indices(m[1]) + "}"
        s = s[: m.start()]
    elif s in ("m/s", "m/s²", "km/h", "N/C", "m·s⁻²"):
        return r"\mathrm{" + _indices(s) + "}"
    s = re.sub(r"(?<![\w.])1/2\s*(?=[a-zA-Zα-ω])", "½", s)
    s = re.sub(r"(?<=\d) (?=\d{3}\b)", " ", s)
    s = s.replace(" ", "").replace("\t", "")
    if re.fullmatch(r"\^[a-zA-Z]", s):
        s = "{}" + s
    return _expression(s).replace(" ", r"\,") + unit


def _legacy_runs(text):
    # A run of English prose beside an equation is not part of that equation.
    for chunk in re.split(
        r"((?<!\S)(?!(?:[dvt](?:min|max))\b)[A-Za-z]{4,}(?!\S))", text
    ):
        if chunk:
            yield from _legacy_chunk(chunk)


def _legacy_chunk(text):
    start = 0
    for match in _CANDIDATE.finditer(text):
        a, b = match.span()
        # Exclude structural prefixes, list markers and unmatched surrounding punctuation.
        lead = re.match(r"^(?:(?:\(\d+\)|\d+\(\d+\))\s*)", text[a:b])
        if lead and len(lead[0]) < b - a and text[a + len(lead[0])] not in "/^=＝×":
            a += len(lead[0])
        while a < b and text[a] in "·/ ":
            a += 1
        while b > a and text[b - 1] in "·/ ":
            b -= 1
        if a >= b:
            continue
        raw = text[a:b]
        if raw.count("(") != raw.count(")") or raw.count("[") != raw.count("]"):
            continue
        if re.fullmatch(r"\d+(?:\.\d+)?\s*/\s*\d+", raw) and (
            text[b:].lstrip().startswith("分")
            or text[max(0, a - 1) : a] == "第"
            or re.search(
                r"得分|满分|估评|已核|成绩|分数|计分|合计|共得|总分",
                text[max(0, a - 10) : a],
            )
            or re.fullmatch(r"\d+\s+/\s+\d+", raw)
        ):
            continue
        tex = legacy_tex(raw)
        if not tex:
            continue
        if a > start:
            yield text[start:a], None
        yield raw, tex
        start = b
    if start < len(text):
        yield text[start:], None


def runs(text):
    """Yield (original, TeX or None). No user HTML is interpreted."""
    start = 0
    for m in _EXPLICIT.finditer(text):
        yield from _checked_legacy(text[start : m.start()])
        tex = next(g for g in m.groups() if g is not None).strip()
        yield m[0], tex
        start = m.end()
    yield from _checked_legacy(text[start:])


def _checked_legacy(tail):
    if re.search(r"\\(?:frac|sqrt|begin|left|vec)\b|\\[([]|\$[a-zA-Z\\]", tail):
        raise ValueError("公式缺少配对的 $...$ 或命令未置于公式内：" + tail[:60])
    for raw, tex in _legacy_runs(tail):
        if not tex and re.search(r"\^(?:[({\w]|$)|[A-Za-z]_\{", raw):
            raise ValueError("公式未能识别，请用 $...$ 标明范围：" + raw[:80])
        yield raw, tex


@dataclass(frozen=True)
class Formula:
    width: float
    up: float
    down: float
    glyphs: tuple
    rules: tuple

    def paint(self, c, x, y, em, color):
        c.saveState()
        c.translate(x, y)
        c.scale(em, em)
        c.setFillColor(color)
        for name, z, ch, dx, dy in self.glyphs:
            c.setFont(name, z)
            c.drawString(dx, dy, ch)
        for rule in self.rules:
            c.rect(*rule, stroke=0, fill=1)
        c.restoreState()


@lru_cache(maxsize=1)
def _parser():
    from matplotlib.font_manager import FontProperties
    from matplotlib.mathtext import MathTextParser

    return MathTextParser("path"), FontProperties(size=64, math_fontfamily="stix")


@lru_cache(maxsize=64)
def _font(path):
    name = "WY_" + Path(path).stem
    pdfmetrics.registerFont(TTFont(name, str(path)))
    return name


@lru_cache(maxsize=1024)
def typeset(tex):
    """Widths and offsets in ems. No raster conversion on the PDF path."""
    if len(tex) > 1500 or tex.count("{") > 160:
        raise ValueError("公式过长，请拆成独立等式")
    with _LOCK:
        try:
            parser, prop = _parser()
            labels = iter(re.findall(_CJK, tex))
            normalized = (
                re.sub(_CJK, "@", tex)
                .replace(r"\dfrac", r"\frac")
                .replace(r"\tfrac", r"\frac")
            )
            normalized = normalized.replace(r"\le ", r"\leq ").replace(
                r"\ge ", r"\geq "
            )
            layout = parser.parse("$" + normalized + "$", dpi=72, prop=prop)
        except ImportError as e:
            raise ValueError(
                "排版公式需要 matplotlib，请按 requirements.txt 安装依赖"
            ) from e
        except (ValueError, RuntimeError, RecursionError) as e:
            raise ValueError("公式无法排版，请检查分组或命令：" + tex[:90]) from e
        glyphs = []
        for ft, z, code, x, y in layout.glyphs:
            ch = chr(code)
            if ch == "@" and re.search(_CJK, tex):
                name = _font(
                    Path(__file__).resolve().parent
                    / "assets"
                    / "WenyuanSans-Regular.ttf"
                )
                ch = next(labels)
                z *= 0.88
            else:
                name = _font(ft.fname)
            if ord(ch) not in pdfmetrics.getFont(name).face.charToGlyph:
                raise ValueError("数学字体缺字：" + ch + "，请检查 " + tex[:60])
            glyphs.append((name, z / 64, ch, x / 64, y / 64))
        rules = tuple(tuple(t / 64 for t in r) for r in layout.rects)
        return Formula(
            layout.width / 64,
            (layout.height - layout.depth) / 64,
            layout.depth / 64,
            tuple(glyphs),
            rules,
        )


@dataclass(frozen=True)
class Piece:
    value: str
    size: float
    font: str
    color: object
    width: float
    math: Formula | None = None

    def paint(self, c, x, y):
        if self.math:
            self.math.paint(c, x + 0.07 * self.size, y, self.size, self.color)
        else:
            c.setFillColor(self.color)
            c.setFont(self.font, self.size)
            c.drawString(x, y, self.value)


def pieces(text, font, size, color, limit):
    for raw, tex in runs(text):
        if tex:
            formula = typeset(tex)
            em = min(size * 1.10, limit / (formula.width + 0.14))
            if em < 0.73 * size:
                raise ValueError("单行公式过宽，请在等号处拆为两式：" + raw[:60])
            yield Piece(raw, em, font, color, (formula.width + 0.14) * em, formula)
        else:
            for word in re.findall(r"[A-Za-z0-9]+(?:\.\d+)?|.", raw, re.DOTALL):
                yield Piece(
                    word, size, font, color, pdfmetrics.stringWidth(word, font, size)
                )


def _lines(parts, width):
    row = []
    used = 0
    for p in parts:
        if p is None:
            yield row
            row = []
            used = 0
            continue
        if p.value.isspace() and not row:
            continue
        if row and used + p.width > width + 0.01:
            carry = []
            if (
                len(row) > 1
                and (
                    p.value in "。，、！？；：）】」》”" or row[-1].value in "（【「《“"
                )
                and row[-1].width + p.width < width
            ):
                carry = [row.pop()]
            yield row
            row = carry
            used = sum(x.width for x in row)
            if not row and p.value.isspace():
                continue
        row.append(p)
        used += p.width
    if row:
        yield row


def paint_row(c, x, y, row):
    # Merge adjacent text back into a single PDF text run for selection and search.
    group = []

    def flush(x):
        if group:
            first = group[0]
            replace(first, value="".join(p.value for p in group)).paint(c, x, y)
            x += sum(p.width for p in group)
            group.clear()
        return x

    for p in row:
        if p.math:
            x = flush(x)
            p.paint(c, x, y)
            x += p.width
        else:
            if group and (p.font, p.size, p.color) != (
                group[0].font,
                group[0].size,
                group[0].color,
            ):
                x = flush(x)
            group.append(p)
    flush(x)


class MathParagraph(Flowable):
    def __init__(self, plain):
        super().__init__()
        self.style = plain.style
        self.fragments = plain.frags
        self.spaceAfter = getattr(self.style, "spaceAfter", 0)
        self.spaceBefore = getattr(self.style, "spaceBefore", 0)
        self.keepWithNext = getattr(self.style, "keepWithNext", False)

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.height = 0
        self.rows = []

        def content():
            for f in self.fragments:
                if getattr(f, "lineBreak", False):
                    yield None
                else:
                    yield from pieces(
                        f.text, f.fontName, f.fontSize, f.textColor, availWidth
                    )

        for row in _lines(content(), availWidth):
            size = self.style.fontSize
            up = max([size * 0.86] + [p.math.up * p.size for p in row if p.math])
            down = max([size * 0.2] + [p.math.down * p.size for p in row if p.math])
            height = max(self.style.leading, up + down + 0.24 * size)
            self.rows.append((self.height + up + (height - up - down) / 2, row))
            self.height += height
        return self.width, self.height

    def draw(self):
        c = self.canv
        style = self.style
        if style.backColor:
            pad = style.borderPadding or 0
            c.setFillColor(style.backColor)
            c.rect(
                -pad,
                -pad,
                self.width + 2 * pad,
                self.height + 2 * pad,
                stroke=0,
                fill=1,
            )
        for dy, row in self.rows:
            paint_row(c, 0, self.height - dy, row)


def paragraph(markup, style):
    # Entities inside e.g. $a<b$ can split a single formula across Paragraph fragments.
    plain = PlainParagraph(markup, style)
    merged = []
    for f in plain.frags:
        if (
            merged
            and not getattr(f, "lineBreak", False)
            and not getattr(merged[-1], "lineBreak", False)
            and (f.fontName, f.fontSize, f.textColor)
            == (merged[-1].fontName, merged[-1].fontSize, merged[-1].textColor)
        ):
            merged[-1].text += f.text
        else:
            merged.append(f)
    plain.frags = merged
    if any(tex for f in plain.frags for _, tex in runs(getattr(f, "text", ""))):
        return MathParagraph(plain)
    return plain


def fixed_lines(text, width, font, size, color, line_height):
    """Short fixed-grid captions. Keep each expression intact at a line break."""
    chunks = list(pieces(text, font, size, color, width))
    for i, p in enumerate(chunks):
        if p.math:
            scale = min(
                1,
                (line_height * 0.74) / (max(p.math.up, 0.01) * p.size),
                (line_height * 0.32) / (max(p.math.down, 0.01) * p.size),
            )
            if p.size * scale < 0.68 * size:
                raise ValueError("公式超出短摘要，请简写或移到附件：" + p.value[:60])
            chunks[i] = replace(p, width=p.width * scale, size=p.size * scale)
    return list(_lines(chunks, width))


def summary_rows(text, width, font, size, color, leading, limit):
    """Keep the existing poster's ellipsis convention, but never cut through a formula."""
    for factor in (1, 0.94, 0.88):
        rows = fixed_lines(text, width, font, size * factor, color, leading)
        if len(rows) <= limit:
            return rows, False
    final = rows[limit - 1]
    dots = next(pieces("…", font, size * factor, color, width))
    if any(p.math for row in rows[limit:] for p in row):
        raise ValueError("摘要末尾的公式无法放入版面，请缩短文字或移至附件")
    while final and sum(p.width for p in final) + dots.width > width:
        if final[-1].math:
            raise ValueError("摘要公式过宽，请缩短文字或移至附件")
        final.pop()
    final.append(dots)
    return rows[:limit], True


@lru_cache(maxsize=512)
def _inline_img(tex):
    # HTML readers need no network, scripts, fonts or TeX plug-ins.
    import fitz
    from reportlab.pdfgen.canvas import Canvas

    formula = typeset(tex)
    h = formula.up + formula.down + 0.16
    w = formula.width + 0.16
    b = io.BytesIO()
    c = Canvas(b, pagesize=(w * 20, h * 20))
    formula.paint(c, 1.6, (formula.down + 0.08) * 20, 20, colors.HexColor("#173A5A"))
    c.showPage()
    c.save()
    with fitz.open(stream=b.getvalue(), filetype="pdf") as pdf:
        png = pdf[0].get_pixmap(matrix=fitz.Matrix(3, 3), alpha=True).tobytes("png")
    encoded = base64.b64encode(png).decode("ascii")
    return (
        f'<img class="formula" style="width:{w * 1.1:.3f}em;height:{h * 1.1:.3f}em;'
        f'vertical-align:-{(formula.down + 0.08) * 1.1:.3f}em;max-width:100%;object-fit:contain" '
        f'alt="{html.escape(tex, quote=True)}" src="data:image/png;base64,{encoded}">'
    )


def rich_html(text):
    return "".join(
        _inline_img(tex) if tex else html.escape(s).replace("\n", "<br>")
        for s, tex in runs(str(text if text is not None else ""))
    )
