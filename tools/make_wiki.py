#!/usr/bin/env python3
"""The handout of a lab as GitHub wiki pages: one page per section, the same text, figures as PNG.

    python3 tools/make_wiki.py ../ohm-kalman-localization ../ohm-kalman-localization.wiki

Reads docs/<name>.tex of the lab (the students' repository: no solutions in it), sets it once with latexmk for
the numbers of sections, tables, figures and equations, renders every figure with the preamble of the handout,
and writes into the wiki folder (a clone of <repo>.wiki.git):

    Home.md                 title, the facts of the lab and section 1
    <n>-<title>.md          one page per further section
    _Sidebar.md             the contents, on every page
    _Footer.md              link to the PDF
    images/*.png            the figures

Commands go into code blocks (copy button on GitHub), equations into ```math blocks. Pages of an earlier run
that no section produces any more are removed; other files in the wiki folder are left alone.
Every STUDENT/TODO box links its lines in student/ and shows the placeholder there, folded away.
After a change of the handout or of a template: regenerate, or see whether it is needed with --check.
Needs latexmk, pdflatex and pdftoppm.
"""
import argparse
import base64
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import zlib

ICONS = {"faClock": "⏱", "faUsers": "👥", "faBook": "📖", "faFolderOpen": "📂", "faPen": "✏️",
         "faLightbulb": "💡", "faTerminal": "▶", "faEye": "👁", "faCheckCircle": "✅",
         "faQuestionCircle": "❓", "faGraduationCap": "🎓"}
DROP = {"newpage", "clearpage", "noindent", "sloppy", "centering", "raggedright", "small", "footnotesize",
        "scriptsize", "large", "Large", "LARGE", "normalsize", "bfseries", "mdseries", "smallskip", "medskip",
        "bigskip", "hfill", "hfil", "unskip", "nobreak", "null", "linewidth", "arraybackslash", "toprule",
        "midrule", "bottomrule", "hline", "protect", "relax", "kern0pt", "ttfamily", "itshape", "selectfont"}
DROP_ARGS = {"hspace": 1, "vspace": 1, "color": 1, "label": 1, "renewcommand": 2, "setlength": 2,
             "addtocounter": 2, "solution": 1, "InputIfFileExists": 3, "penalty": 0, "hskip": 0}
TEXT = {"textdegree": "°", "textasciitilde": "~", "dots": "…", "ldots": "…", "LaTeX": "LaTeX", "TeX": "TeX",
        "quad": " ", "qquad": "  ", "enspace": " ", "today": "", "&": "&", "%": "%", "$": "$", "#": "#",
        "_": "_", "{": "{", "}": "}", ",": " ", ";": " ", ":": " ", "!": "", " ": " ", "@": "", "/": "",
        "-": ""}
KINDS = {"section": "section", "subsection": "section", "subsubsection": "section", "table": "table",
         "figure": "fig.", "equation": "eq.", "AMS": "eq."}
PLURAL = {"section": "sections", "table": "tables", "fig.": "figs.", "eq.": "eqs."}
SHELL = re.compile(r"^(ros2|git|colcon|source|sudo|python3|cd|export|rqt|\./|pip|make|ls|cat|mkdir)\b")
PY = re.compile(r"^(import |from |def |class |raise |return |\w+(\.\w+)*\s*(=|@|\*|\[|\()|#|np\.)")


# ---------------------------------------------------------------- reading LaTeX
def group(s, i, open_="{", close="}"):
    """The text of the group starting at s[i] (which is open_) and the index after its end."""
    assert s[i] == open_, (s[i:i + 40], open_)
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    raise ValueError("unbalanced group: " + s[i:i + 60])


def skip_space(s, i):
    while i < len(s) and s[i] in " \t\n":
        i += 1
    return i


def args(s, i, n, optional=False):
    """n mandatory {} arguments after s[i] (and first an optional [] one); returns (opt, [args], index)."""
    opt = None
    j = skip_space(s, i)
    if optional and j < len(s) and s[j] == "[":
        opt, i = group(s, j, "[", "]")
    out = []
    for _ in range(n):
        j = skip_space(s, i)
        if j < len(s) and s[j] == "{":
            a, i = group(s, j)
        else:                                  # a single token, e.g. \frac 12
            m = re.match(r"\\[a-zA-Z]+|\\.|.", s[j:], re.S)
            a, i = m.group(0), j + len(m.group(0))
        out.append(a)
    return opt, out, i


def command(s, i):
    """The name of the command at s[i] == '\\' and the index after it."""
    m = re.match(r"\\([a-zA-Z@]+\*?|.)", s[i:], re.S)
    return m.group(1), i + len(m.group(0))


def environment(s, i, name):
    """Body of \\begin{name} that starts at s[i] (just after \\begin{name}) and the index after \\end{name}."""
    depth, j = 1, i
    pattern = re.compile(r"\\(begin|end)\{" + re.escape(name) + r"\}")
    while True:
        m = pattern.search(s, j)
        if not m:
            raise ValueError("no \\end{%s}" % name)
        depth += 1 if m.group(1) == "begin" else -1
        if depth == 0:
            return s[i:m.start()], m.end()
        j = m.end()


def strip_comments(text):
    out = []
    for line in text.split("\n"):
        m = re.search(r"(?<!\\)%", line)
        out.append(line[:m.start()] if m else line)
    return "\n".join(out)


def split_top(s, sep):
    """Split s at sep outside of {} groups and \\begin..\\end."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(s):
        if s[i] == "\\":
            if s.startswith(sep, i) and depth == 0 and sep.startswith("\\"):
                parts.append(s[start:i])
                i += len(sep)
                start = i
                continue
            name, j = command(s, i)
            if name in ("begin", "end"):
                depth += 1 if name == "begin" else -1
            i = j
            continue
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
        elif depth == 0 and s.startswith(sep, i):
            parts.append(s[start:i])
            i += len(sep)
            start = i
            continue
        i += 1
    parts.append(s[start:])
    return parts


def macros(preamble):
    """{name: (number of args, default of the optional first arg or None, body)} of \\newcommand and
    \\renewcommand in the preamble, and {name: number of args} of \\newtcolorbox."""
    found, boxes = {}, {}
    for m in re.finditer(r"\\(?:re)?newcommand\{\\([a-zA-Z]+)\}", preamble):
        i = m.end()
        n, default = 0, None
        if preamble[i] == "[":
            num, i = group(preamble, i, "[", "]")
            n = int(num)
            if preamble[i] == "[":
                default, i = group(preamble, i, "[", "]")
        body, i = group(preamble, i)
        found[m.group(1)] = (n, default, body)
    for m in re.finditer(r"\\newtcolorbox\{(\w+)\}(?:\[(\d)\])?", preamble):
        boxes[m.group(1)] = int(m.group(2) or 0)
    return found, boxes


def expand(body, values):
    for k, v in enumerate(values, 1):
        body = body.replace("#%d" % k, v)
    return body


# ---------------------------------------------------------------- the converter
class Wiki:
    def __init__(self, tex, aux, repo, pdf_url, docs):
        self.docs = docs
        self.repo = repo
        self.blocks = {}                        # block -> (student/<file>, first, last, text), see code_lines
        self.blob = ""
        self.pdf_url = pdf_url
        text = open(tex, encoding="utf-8").read()
        self.listings = []

        def keep(m):                            # listings are taken out before the comments go
            self.listings.append(m.group(1))
            return "\\LISTING{%d}" % (len(self.listings) - 1)
        text = re.sub(r"\\begin\{lstlisting\}(?:\[[^\]]*\])?\n?(.*?)\\end\{lstlisting\}", keep, text, flags=re.S)
        text = strip_comments(text)
        self.preamble, rest = text.split("\\begin{document}", 1)
        self.body = rest.split("\\end{document}", 1)[0]
        self.macros, self.boxes = macros(self.preamble)
        self.labels = {}                        # label -> (kind, number)
        for m in re.finditer(r"\\newlabel\{([^}@]+)@cref\}\{\{\[([^\]]*)\]\[[^\]]*\]\[[^\]]*\]([^}]*)\}",
                             open(aux, encoding="utf-8").read()):
            self.labels[m.group(1)] = (m.group(2), m.group(3))
        self.where = {}                         # label -> (page, anchor)
        self.figures = []                       # (image name, LaTeX of the figure)
        self.warnings = set()

    # ---- references
    def ref_text(self, label, number_only=False):
        kind, number = self.labels.get(label, ("?", "??"))
        word = KINDS.get(kind, kind)
        shown = "(%s)" % number if word == "eq." else number
        return shown if number_only else "%s %s" % (word, shown), word

    def link(self, label, text):
        page, anchor = self.where.get(label, (None, None))
        if page is None:
            return text
        target = page if page != self.page else ""
        if anchor:
            target += "#" + anchor
        return "[%s](%s)" % (text, target) if target else text

    def cref(self, labels, capital=False):
        labels = [x.strip() for x in labels.split(",")]
        parts = []
        for k, label in enumerate(labels):
            text, word = self.ref_text(label)
            if k > 0:
                text = text.split(" ", 1)[1]
            parts.append(self.link(label, text))
        if len(parts) > 1:
            word = self.ref_text(labels[0])[1]
            first = parts[0].replace(word + " ", PLURAL.get(word, word) + " ", 1)
            parts = [first] + parts[1:]
            out = ", ".join(parts[:-1]) + " and " + parts[-1]
        else:
            out = parts[0]
        return out[0].upper() + out[1:] if capital and out[0] != "[" else \
            (out.replace("[s", "[S", 1) if capital else out)

    # ---- inline text
    def code(self, s):
        """The text of \\thema{...} etc. as inline code."""
        s = s.replace("\\kern0pt", "").replace("-{}-", "--")
        s = re.sub(r"\\(textasciitilde|textbackslash)(\{\})?", lambda m: "~" if m.group(1) == "textasciitilde"
                   else "\\", s)
        s = re.sub(r"\\([_$&#%{}])", r"\1", s)
        s = re.sub(r"\\textcolor\{[^}]*\}\{(.*)\}", r"\1", s)
        s = re.sub(r"\\(mbox|textrm|emph)\{(.*?)\}", r"\2", s)
        s = re.sub(r"[{}]", "", s)
        s = s.replace("\\,", " ").replace("~", " ").replace("\\dots", "...")
        if "\\" in s:
            self.warnings.add("code with a command: " + s)
        tick = "``" if "`" in s else "`"
        pad = " " if tick == "``" else ""
        return "%s%s%s%s%s" % (tick, pad, s, pad, tick)

    def math(self, s):
        """LaTeX math with the macros of the preamble expanded."""
        s = re.sub(r"\\label\{([^}]*)\}", "", s)
        s = re.sub(r"\\(thema|datei)\{", r"\\texttt{", s)
        s = re.sub(r"\\operatorname\*?\{([^}]*)\}", r"\\mathrm{\1}", s)     # GitHub: "macros not allowed"
        for _ in range(4):
            changed = False
            for name, (n, default, body) in self.macros.items():
                if name in ("thema", "datei", "minutes", "solution"):
                    continue
                pattern = re.compile(r"\\" + name + r"(?![a-zA-Z])")
                m = pattern.search(s)
                while m:
                    _, values, end = args(s, m.end(), n)
                    s = s[:m.start()] + "{" + expand(body, values) + "}" + s[end:]
                    changed = True
                    m = pattern.search(s, m.start() + 1)
            if not changed:
                break
        s = s.replace("\\textdegree", "^\\circ")
        return re.sub(r"\s+", " ", s).strip()

    def escape(self, s):
        s = s.replace("---", "—").replace("--", "–").replace("``", "“").replace("''", "”")
        s = re.sub(r"([*_<>\[\]])", r"\\\1", s)
        return s.replace("~", " ")

    # ---- blocks
    def convert(self, s):
        """LaTeX -> list of markdown blocks (strings)."""
        blocks, para = [], []

        def flush():
            text = re.sub(r"[ \t\n]+", " ", "".join(para)).strip()
            text = re.sub(r" ?<br> ?", "<br>", text)
            text = re.sub(r"^(<br>)+|(<br>)+$", "", text)
            if text and text != "<br>":
                blocks.append(text)
            para.clear()

        i = 0
        while i < len(s):
            c = s[i]
            if c == "\n" and re.match(r"\n[ \t]*\n", s[i:]):
                flush()
                i = re.match(r"\n[ \t]*\n\s*", s[i:]).end() + i
                continue
            if c == "{":
                inner, i = group(s, i)
                sub = self.convert(inner)
                if len(sub) == 1:
                    para.append(sub[0])
                else:
                    flush()
                    blocks.extend(sub)
                continue
            if c == "}":
                i += 1
                continue
            if c == "~":
                para.append(" ")
                i += 1
                continue
            if c == "$":
                self.warnings.add("dollar math")
            if c != "\\":
                j = i
                while j < len(s) and s[j] not in "\\{}~" and not (s[j] == "\n" and re.match(r"\n[ \t]*\n", s[j:])):
                    j += 1
                para.append(self.escape(s[i:j]))
                i = j
                continue
            name, j = command(s, i)
            if name == "(":
                end = s.index("\\)", j)
                para.append("$`%s`$" % self.math(s[j:end]))
                i = end + 2
            elif name == "[":
                end = s.index("\\]", j)
                flush()
                blocks.append(self.display(s[j:end]))
                i = end + 2
            elif name == "\\":
                _, _, i = args(s, j, 0, optional=True) if s[skip_space(s, j):skip_space(s, j) + 1] == "[" \
                    else (None, None, j)
                para.append("<br>")
            elif name == "begin":
                _, (env,), k = args(s, j, 1)
                body, i = environment(s, k, env)
                flush()
                blocks.extend(self.env(env, body))
            elif name in ("section", "section*", "subsection", "subsection*", "subsubsection", "subsubsection*",
                          "paragraph"):
                _, (title,), i = args(s, j, 1)
                if name == "paragraph":
                    flush()
                    t = self.inline(title)
                    para.append("**%s**%s " % (t, "" if t.endswith((".", ":", "?")) else ""))
                    continue
                flush()
                blocks.append(self.heading(name, title))
            elif name == "LISTING":
                _, (n,), i = args(s, j, 1)
                flush()
                blocks.append(self.fence(self.listings[int(n)]))
            elif name == "lstinputlisting":
                _, (path,), i = args(s, j, 1, optional=True)
                flush()
                text = open(os.path.join(self.docs, path), encoding="utf-8").read()
                blocks.append(self.fence(text, "text"))
            elif name == "input":
                _, (path,), i = args(s, j, 1)
                flush()
                blocks.append(self.image(path, "\\input{%s}" % path))
            elif name == "includegraphics":
                _, (path,), i = args(s, j, 1, optional=True)
                flush()
                blocks.append(self.picture(path))
            elif name == "resizebox":
                _, (width, _h, inner), i = args(s, j, 3)
                flush()
                blocks.extend(self.convert(inner))
            elif name in ("thema", "datei", "texttt"):
                _, (a,), i = args(s, j, 1)
                para.append(self.code(a))
            elif name in ("emph", "textit"):
                _, (a,), i = args(s, j, 1)
                para.append("*%s*" % self.inline(a).strip())
            elif name == "textbf":
                _, (a,), i = args(s, j, 1)
                para.append("**%s**" % self.inline(a).strip())
            elif name in ("textrm", "mbox", "text", "textsf"):
                _, (a,), i = args(s, j, 1)
                para.append(self.inline(a))
            elif name == "textcolor":
                _, (_c, a), i = args(s, j, 2)
                para.append(self.inline(a))
            elif name == "texorpdfstring":
                _, (a, _b), i = args(s, j, 2)
                para.append(self.inline(a))
            elif name == "href":
                _, (url, a), i = args(s, j, 2)
                para.append("[%s](%s)" % (self.inline(a), url.replace("\\#", "#").replace("\\_", "_")))
            elif name == "url":
                _, (url,), i = args(s, j, 1)
                para.append("<%s>" % url)
            elif name in ("cref", "Cref"):
                _, (a,), i = args(s, j, 1)
                para.append(self.cref(a, capital=name == "Cref"))
            elif name == "ref":
                _, (a,), i = args(s, j, 1)
                para.append(self.link(a, self.ref_text(a, number_only=True)[0]))
            elif name == "minutes":
                _, (a,), i = args(s, j, 1)
                para.append(" ⏱ %s min" % a)
            elif name == "todorow":
                _, (label, a), i = args(s, j, 2)
                flush()
                blocks.append("**%s** %s" % (label, self.inline(a)))
            elif name in ICONS:
                _, _, i = args(s, j, 0, optional=True)
                para.append(ICONS[name] + " ")
            elif name in TEXT:
                para.append(TEXT[name])
                i = j
            elif name == "par":
                flush()
                i = j
            elif name in DROP:
                i = j
            elif name == "label":
                _, (a,), i = args(s, j, 1)
                self.where.setdefault(a, (self.page, self.anchor))
            elif name in DROP_ARGS:
                _, _, i = args(s, j, DROP_ARGS[name], optional=True)
            elif name == "ifdefined":
                end = s.index("\\fi", j)
                i = end + 3
            elif name in self.macros and name not in ("hintcmd",):
                n, default, body = self.macros[name]
                if default is not None:
                    opt, values, i = args(s, j, n - 1, optional=True)
                    values = [default if opt is None else opt] + values
                else:
                    _, values, i = args(s, j, n)
                s = expand(body, values) + s[i:]
                i = 0
            elif name == "hintcmd":
                _, _, i = args(s, j, 1)
            else:
                self.warnings.add("unknown command \\" + name)
                i = j
        flush()
        return blocks

    def inline(self, s):
        out = self.convert(s)
        return " ".join(b for b in out if isinstance(b, str))

    def fence(self, text, lang=None):
        lines = text.rstrip("\n").split("\n")
        if lang is None:
            first = [x.strip() for x in lines if x.strip()]
            if first and all(SHELL.match(x) for x in first):
                lang = "bash"
            elif first and any(PY.match(x) for x in first) and not first[0].startswith("/"):
                lang = "python"
            else:
                lang = "text"
        return "```%s\n%s\n```" % (lang, "\n".join(lines))

    def display(self, body, tag=None):
        """A display equation. GitHub breaks every formula with \\tag into a column of single symbols:
        the number goes at the end, after some space."""
        m = self.math(body)
        found = re.search(r"\s*\\tag\{([^}]*)\}", m)
        if found:
            m, tag = m[:found.start()] + m[found.end():], found.group(1)
        if tag:
            m += " \\qquad\\qquad (%s)" % tag
        return "```math\n%s\n```" % m.strip()

    @staticmethod
    def list_math(block):
        """A ```math block inside a list item. GitHub shows ```math there as code and drops $$...$$ with
        \\begin{pmatrix}; $`\\displaystyle ...`$ works."""
        return "$`\\displaystyle %s`$" % block[len("```math\n"):-len("\n```")].strip()

    def picture(self, path):
        """A raster image of the handout (\\includegraphics): copied as it is."""
        self.pictures.append(path)
        return '<img src="images/%s" alt="%s">' % (os.path.basename(path), os.path.basename(path))

    def image(self, path, latex):
        name = os.path.splitext(os.path.basename(path))[0]
        if name not in [n for n, _ in self.figures]:
            self.figures.append((name, latex))
        return '<img src="images/%s.png" alt="%s">' % (name, name)

    # ---- environments
    def env(self, env, body):
        if env in ("itemize", "enumerate"):
            items = split_top(body, "\\item")[1:]
            out = []
            for k, item in enumerate(items, 1):
                item = re.sub(r"^\[[^\]]*\]", "", item.strip())
                sub = [b for b in self.convert(item) if isinstance(b, str)]
                sub = [self.list_math(b) if b.startswith("```math\n") else b for b in sub]
                mark = "%d. " % k if env == "enumerate" else "- "
                pad = " " * len(mark)
                text = ("\n\n" + pad).join(x.replace("\n", "\n" + pad) for x in sub)
                out.append(mark + text)
            return ["\n".join(out)]
        if env in ("equation", "equation*", "align", "align*", "multline", "multline*", "gather*"):
            return self.equations(env, body)
        if env in ("tabular", "tabularx", "tabular*"):
            return [self.table(env, body)]
        if env in ("center", "minipage", "document", "flushleft"):
            if env == "minipage":
                _, _, k = args(body, 0, 1, optional=True)
                body = body[k:]
            return self.convert(body)
        if env in ("figure", "table"):
            body = re.sub(r"^\s*\[[^\]]*\]", "", body)
            return self.figure(body) if env == "figure" else self.table_float(body)
        if env == "tikzpicture":
            n = sum(1 for x in self.figures if x[0].startswith("inline"))
            name = "inline%d" % (n + 1)
            self.figures.append((name, "\\begin{tikzpicture}%s\\end{tikzpicture}" % body))
            return ['<img src="images/%s.png" alt="figure">' % name]
        if env == "tcolorbox":
            opt = ""
            if body.lstrip().startswith("["):
                k = skip_space(body, 0)
                opt, k = group(body, k, "[", "]")
                body = body[k:]
            m = re.search(r"title=\{(.*?)\}, ", opt)
            if "colback=ohmred," in opt.replace(" ", "") and "title" not in opt:
                lines = " ".join(b for b in self.convert(body) if isinstance(b, str)).split("<br>")
                return ["**%s**" % lines[0].strip(), "# " + lines[1].strip()] + \
                    ["*%s*" % x.strip() for x in lines[2:] if x.strip()]
            title = self.inline(m.group(1)) if m else ""
            return self.box(title, self.convert(body))
        if env in self.boxes:
            return self.named_box(env, body)
        self.warnings.add("unknown environment " + env)
        return self.convert(body)

    def named_box(self, env, body):
        n = self.boxes[env]
        _, values, k = args(body, 0, n)
        body = body[k:]
        if env == "todo":
            if n == 2:
                hint, title = values
                head = "✏️ **%s**" % self.inline(title)
            else:
                hint = values[0]
                head = "✏️ **STUDENT %s**" % hint
            head += self.where_in_code(hint)
            head += " &nbsp; 💡 `python3 hint.py %s`" % hint if hint else ""
            return self.box(head, self.convert(body) + self.placeholder(hint), raw=True)
        titles = {"script": "📖 Lecture script, %s", "theory": "🎓 %s",
                  "questions": "❓ Questions on the theory, before you code", "checkpoint": "✅ Checkpoint",
                  "seebox": "👁 What you should see", "note": ""}
        title = titles.get(env, env)
        if "%s" in title:
            title = title % self.inline(values[0])
        return self.box(title, self.convert(body))

    def where_in_code(self, block):
        """' 📄 [student/x.py, lines a–b](link)' for a block of the code, or '' if it is not found."""
        if block not in self.blocks:
            return ""
        path, first, last, _ = self.blocks[block]
        lines = "line %d" % first if first == last else "lines %d–%d" % (first, last)
        return " &nbsp; 📄 [`%s`, %s](%s)" % (path, lines, self.line_url(block))

    def line_url(self, block):
        path, first, last, _ = self.blocks[block]
        return "%s/%s#L%d" % (self.blob, path, first) + ("-L%d" % last if last > first else "")

    def placeholder(self, block):
        """The placeholder of a block in the template, folded away: [markdown] or [] if it is not found."""
        if block not in self.blocks:
            return []
        path, _, _, text = self.blocks[block]
        return ["<details><summary>Placeholder %s in <code>%s</code></summary>\n\n```python\n%s\n```\n\n</details>"
                % (escape_html(block), path, text)]

    def box(self, title, blocks, raw=False):
        parts = []
        if title:
            parts.append(title if raw else "**%s**" % title)
        parts += [b for b in blocks if isinstance(b, str)]
        text = "\n\n".join(parts)
        return ["\n".join(("> " + line).rstrip() for line in text.split("\n"))]

    def equations(self, env, body):
        numbered = not env.endswith("*")
        labels = re.findall(r"\\label\{([^}]*)\}", body)
        for label in labels:
            self.where[label] = (self.page, self.anchor)
        if env.startswith("align"):
            rows = [r for r in split_top(body, "\\\\") if r.strip()]
            if numbered:                       # one aligned block, the number at the end of each row
                out = []
                for row in rows:
                    m = self.math(row.replace("\\nonumber", ""))
                    found = re.search(r"\s*\\tag\{([^}]*)\}", m)
                    if found:
                        m, tag = m[:found.start()] + m[found.end():], found.group(1)
                    elif "\\nonumber" in row:
                        tag = None
                    else:
                        lab = re.search(r"\\label\{([^}]*)\}", row)
                        tag = self.labels.get(lab.group(1), ("", "?"))[1] if lab else self.next_eq()
                    out.append(m.strip() + (" \\qquad\\qquad (%s)" % tag if tag else ""))
                return ["```math\n\\begin{aligned}\n%s\n\\end{aligned}\n```" % " \\\\\n".join(out)]
            return ["```math\n\\begin{aligned}\n%s\n\\end{aligned}\n```" % " \\\\\n".join(
                self.math(r) for r in rows)]
        tag = None
        if numbered and "\\tag" not in body:
            tag = self.labels[labels[0]][1] if labels and labels[0] in self.labels else self.next_eq()
            if labels:
                self.eq_counter = int(tag) if tag.isdigit() else self.eq_counter
        return [self.display(body, tag)]

    def next_eq(self):
        self.eq_counter += 1
        return str(self.eq_counter)

    def table(self, env, body):
        k = 0
        if env != "tabular":
            _, _, k = args(body, 0, 1)                 # width
        _, _, k = args(body, k, 1)                     # columns
        body = body[k:]
        header_rows = None
        if "\\midrule" in body:
            head, rest = body.split("\\midrule", 1)
            header_rows = [r for r in split_top(head.replace("\\toprule", ""), "\\\\") if r.strip()]
            body = rest
        rows = [r for r in split_top(body.replace("\\bottomrule", "").replace("\\toprule", ""), "\\\\")
                if r.strip()]
        # the running box: terminal 1 / terminal 2 rows become code blocks
        cells = [split_top(r, "&") for r in rows]
        if cells and all(len(c) == 2 and re.match(r"\s*terminal \d", c[0]) for c in cells) and header_rows is None:
            return self.terminals(cells)

        def cell(text):
            text = re.sub(r"\\multicolumn\{(\d+)\}\{[^}]*\}\{(.*)\}", lambda m: m.group(2) + "\x02" * (int(m.group(1)) - 1),
                          text.strip(), flags=re.S)
            out = self.inline(text).replace("|", "\\|").replace("\x02", "")
            return out.strip()

        def row(r):
            parts = []
            for c in split_top(r, "&"):
                n = re.match(r"\s*\\multicolumn\{(\d+)\}", c)
                parts.append(cell(c))
                parts += [""] * ((int(n.group(1)) - 1) if n else 0)
            return parts
        body_rows = [row(r) for r in rows]
        width = max(len(r) for r in body_rows)
        head = [""] * width
        if header_rows:
            head = row(header_rows[-1])
        lines = ["| " + " | ".join(head + [""] * (width - len(head))) + " |",
                 "|" + "---|" * width]
        for r in body_rows:
            r = r + [""] * (width - len(r))
            lines.append("| " + " | ".join(x if x else " " for x in r) + " |")
        return "\n".join(lines)

    def terminals(self, cells):
        out = []
        for name, content in cells:
            for macro, (n, _, body) in self.macros.items():
                if n == 0:
                    content = re.sub(r"\\" + macro + r"(?![a-zA-Z])", lambda _m: body, content)
            label = self.inline(name).strip()
            m = re.search(r"\\texttt\{", content)
            if not m:
                out.append("%s: %s" % (label, self.inline(content).strip()))
                continue
            inner, _ = group(content, m.end() - 1)
            extra = re.search(r"\\mbox\{\\textcolor\{[^}]*\}\{\[(.*?)\]\}\}", inner)
            if extra:                          # an optional part in grey: the command without it, then with it
                inner = inner[:extra.start()].rstrip() + "\\textrm{or}" + inner[:extra.start()].rstrip() + \
                    " " + extra.group(1)
            pieces = re.split(r"\\text(?:rm|sf)\{([^}]*)\}", inner)
            commands, between = [pieces[0]], []
            for k in range(1, len(pieces), 2):
                between.append(pieces[k].strip(" ,"))
                commands.append(pieces[k + 1])
            text = [self.code(c)[1:-1].strip() for c in commands]
            if not any(text):                  # a terminal with nothing to run in this task
                continue
            prefix = text[0].split("--ros-args")[0] + "--ros-args " if "--ros-args" in text[0] else ""
            if extra:
                prefix = ""
            out.append("%s:" % label)
            out.append("```bash\n%s\n```" % text[0])
            for word, cmd in zip(between, text[1:]):
                out.append(word.strip() + ":" if word.strip() else "then:")
                out.append("```bash\n%s%s\n```" % (prefix, cmd.strip()))
        return "\n\n".join(out)

    def table_float(self, body):
        cap = re.search(r"\\caption\{", body)
        caption, end = group(body, cap.end() - 1)
        label = re.search(r"\\label\{([^}]*)\}", body)
        number = self.labels.get(label.group(1), ("", "?"))[1] if label else "?"
        if label:
            self.where[label.group(1)] = (self.page, self.anchor)
        rest = body[:cap.start()] + body[end:]
        out = ["**Table %s:** %s" % (number, self.inline(caption))]
        out += [b for b in self.convert(rest) if isinstance(b, str)]
        return out

    def figure(self, body):
        cap = re.search(r"\\caption\{", body)
        caption, end = group(body, cap.end() - 1)
        label = re.search(r"\\label\{([^}]*)\}", body)
        number = self.labels.get(label.group(1), ("", "?"))[1] if label else "?"
        if label:
            self.where[label.group(1)] = (self.page, self.anchor)
        rest = body[:cap.start()] + body[end:]
        out = [b for b in self.convert(rest) if isinstance(b, str)]
        out.append("*Figure %s: %s*" % (number, self.inline(caption).strip()))
        return out

    # ---- headings and pages
    def heading(self, kind, title):
        """A heading of a section page; registers the anchor for the labels that follow."""
        minutes = re.search(r"\\minutes\{([^}]*)\}", title)
        title = re.sub(r"\\minutes\{[^}]*\}", "", title)
        text = self.inline(title).strip()
        base, star = kind.rstrip("*"), kind.endswith("*")
        if base == "subsection" and not star:
            self.counters[1] += 1
            self.counters[2] = 0
            text = "%d.%d %s" % (self.counters[0], self.counters[1], text)
        elif base == "subsubsection" and not star:
            self.counters[2] += 1
            text = "%d.%d.%d %s" % (self.counters[0], self.counters[1], self.counters[2], text)
        level = {"subsection": 2, "subsubsection": 3}[base] + (1 if self.page == "Home" else 0)
        self.anchor = anchor(text)
        if base == "subsection" and not star:
            self.sidebar.append("  - [%s](%s#%s)" % (text, self.page, self.anchor))
        out = "#" * level + " " + text
        return out + ("\n\n⏱ %s min" % minutes.group(1) if minutes else "")

    def pages(self):
        """[(file name without .md, markdown)] and the sidebar. Two passes: the first finds where the labels are."""
        for final in (False, True):
            self.eq_counter = 0
            self.counters = [0, 0, 0]
            self.figures = []
            self.pictures = []
            self.sidebar = []
            out = {"Home": []}
            order = ["Home"]
            self.page, self.anchor = "Home", None
            for chunk in re.split(r"(?=\\section\*?\{)", self.body):
                m = re.match(r"\\section(\*?)\{", chunk)
                md = []
                if m:
                    title, k = group(chunk, m.end() - 1)
                    minutes = re.search(r"\\minutes\{([^}]*)\}", title)
                    title = re.sub(r"\\minutes\{[^}]*\}", "", title)
                    note = None
                    if "\\hfill" in title:               # a note at the right margin, e.g. "if time is left"
                        title, note = title.split("\\hfill", 1)
                        note = self.inline(note).strip()
                    self.counters = [self.counters[0] + 1, 0, 0]
                    head = "%d %s" % (self.counters[0], self.inline(title).strip())
                    self.page = "Home" if self.counters[0] == 1 else slug(head)
                    self.anchor = anchor(head) if self.page == "Home" else None
                    self.sidebar.append("- [%s](%s)" % (head, self.page))
                    if self.page == "Home":
                        md.append("## " + head)
                    if minutes:
                        md.append("⏱ %s min" % minutes.group(1))
                    if note:
                        md.append("*%s*" % note)
                    chunk = chunk[k:]
                    if self.page not in out:
                        out[self.page] = []
                        order.append(self.page)
                md += [b for b in self.convert(chunk) if isinstance(b, str)]
                out[self.page] += md
        pages = [(page, "\n\n".join(out[page]) + "\n") for page in order]
        return [(page, self.link_mentions(text)) for page, text in pages], self.sidebar

    def link_mentions(self, text):
        """'TODO E1a', 'and E1b', 'to E2c' in plain text: linked to their lines, when the ids have letters.
        A paragraph that starts with 'TODO E1a' gets the placeholders of the ids it names below it."""
        ids = [b for b in self.blocks if re.fullmatch(r"[A-Z]\d[a-z]", b)]
        if not ids:
            return text
        mention = re.compile(r"((?:TODO |and |to |, ))(%s)\b" % "|".join(ids))
        paragraphs = []
        for paragraph in text.split("\n\n"):
            named = [m.group(2) for m in mention.finditer(paragraph)]
            paragraphs.append(mention.sub(lambda m: "%s[%s](%s)" % (m.group(1), m.group(2), self.line_url(m.group(2))),
                                          paragraph))
            if paragraph.startswith("TODO "):
                paragraphs += [p for block in named for p in self.placeholder(block)]
        return "\n\n".join(paragraphs)


def escape_html(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def anchor(text):
    """The id GitHub gives a heading."""
    text = re.sub(r"[`*$]", "", text.lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def slug(title):
    """File name of a wiki page."""
    text = re.sub(r"[`*$]", "", title)
    text = re.sub(r"[^\w\- ]", "", text)
    return re.sub(r" +", "-", text.strip())


# ---------------------------------------------------------------- figures, files
def render(preamble, figures, docs, aux, out, dpi=200):
    """Every figure on a page of its own, cropped (package preview), into out/<name>.png."""
    with tempfile.TemporaryDirectory() as work:
        for item in os.listdir(docs):
            src = os.path.join(docs, item)
            (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, os.path.join(work, item))
        shutil.copy(aux, os.path.join(work, "figures_only.aux"))
        body = "\n".join("\\begin{preview}%s\\end{preview}\n\\clearpage" % latex for _, latex in figures)
        tex = preamble + "\\usepackage[active,tightpage]{preview}\\setlength\\PreviewBorder{6pt}\n" + \
            "\\begin{document}\n" + body + "\n\\end{document}\n"
        with open(os.path.join(work, "figures_only.tex"), "w", encoding="utf-8") as handle:
            handle.write(tex)
        result = subprocess.run(["pdflatex", "-interaction=nonstopmode", "figures_only.tex"], cwd=work,
                                capture_output=True, text=True)
        pdf = os.path.join(work, "figures_only.pdf")
        if not os.path.exists(pdf):
            sys.exit("the figures do not compile:\n" + result.stdout[-3000:])
        os.makedirs(out, exist_ok=True)
        for k, (name, _) in enumerate(figures, 1):
            subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-f", str(k), "-l", str(k), "-singlefile", pdf,
                            os.path.join(out, name)], check=True)


def typeset(docs, name):
    """The .aux of the handout, set in a temporary copy of docs/ (the lab folder stays clean)."""
    work = tempfile.mkdtemp()
    shutil.copytree(docs, os.path.join(work, "docs"))
    folder = os.path.join(work, "docs")
    subprocess.run(["latexmk", "-pdf", "-interaction=nonstopmode", name + ".tex"], cwd=folder,
                   capture_output=True)
    aux = os.path.join(folder, name + ".aux")
    if not os.path.exists(aux):
        sys.exit("latexmk failed in " + folder)
    return aux, work


def code_lines(lab):
    """{block: (student/<file>, first line, last line, placeholder)}: where each block of the template is.

    STUDENT blocks: the comments above their raise NotImplementedError("STUDENT 1.3"), the raise and a return
    right below it. Labs with TODOs (odometry): the hints.dat of the package names the file and the placeholder
    lines of each TODO; a TODO in the docstring of a function takes the whole function, a "# TODO" comment
    right above comes along, and so do further "name = 0.0" placeholders right below."""
    found = {}
    for path in sorted(glob.glob(os.path.join(lab, "student", "*.py"))):
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
        for i, line in enumerate(lines):
            m = re.search(r'raise NotImplementedError\("STUDENT ([\dZ]+\.\d+)"\)', line)
            if not m or m.group(1) in found:
                continue
            first = i
            while first > 0 and lines[first - 1].strip().startswith("#"):
                first -= 1
            last = i + 1 if i + 1 < len(lines) and lines[i + 1].startswith(line[:line.index("raise")] + "return") else i
            found[m.group(1)] = span("student/" + os.path.basename(path), lines, first, last)
    for dat in glob.glob(os.path.join(lab, "*", "hints.dat")):
        try:
            with open(dat, encoding="ascii") as handle:
                data = json.loads(zlib.decompress(base64.b64decode("".join(handle.read().split()))).decode("utf-8"))
        except (OSError, ValueError, zlib.error):
            continue
        for block, entry in data.get("blocks", {}).items():
            if block in found or "file" not in entry or "template" not in entry:
                continue
            with open(os.path.join(lab, "student", entry["file"]), encoding="utf-8") as handle:
                lines = handle.read().split("\n")
            hits, at = [], 0
            for wanted in (w.strip() for t in entry["template"] for w in t.split("\n") if w.strip()):
                k = next((k for k in range(at, len(lines)) if wanted in lines[k]), None)
                if k is None:
                    break
                hits.append(k)
                at = k
            if not hits:
                continue
            first, last = min(hits), max(hits)
            indent = len(lines[first]) - len(lines[first].lstrip())
            func = next((k for k in range(first, -1, -1) if re.match(r"\s*def ", lines[k])
                         and len(lines[k]) - len(lines[k].lstrip()) < max(indent, 1)), None)
            if func is not None and "TODO" in lines[func + 1] and lines[func + 1].strip().startswith('"""'):
                first = func                                # the TODO is the function: show all of it
                while last + 1 < len(lines) and lines[last + 1].strip():
                    last += 1
            else:
                if first > 0 and re.match(r"\s*# TODO", lines[first - 1]):
                    first -= 1
                while last + 1 < len(lines) and re.fullmatch(r"\s*\w+ = 0\.0\s*(#.*)?", lines[last + 1]):
                    last += 1
            found[block] = span("student/" + entry["file"], lines, first, last)
    return found


def span(path, lines, first, last):
    """(path, first line, last line, the lines in between without their common indent), lines counted from 1."""
    return path, first + 1, last + 1, textwrap.dedent("\n".join(lines[first:last + 1]))


def remote(lab):
    url = subprocess.run(["git", "-C", lab, "remote", "get-url", "origin"], capture_output=True,
                         text=True).stdout.strip()
    m = re.search(r"github\.com[:/](.+?)(\.git)?$", url)
    return m.group(1) if m else None


def read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("lab", help="folder of the lab (the students' repository)")
    ap.add_argument("wiki", help="folder of the wiki (a clone of <repo>.wiki.git)")
    ap.add_argument("--check", action="store_true",
                    help="write nothing; exit 1 if the pages of the wiki no longer match handout and templates")
    a = ap.parse_args(argv)
    if a.check:
        with tempfile.TemporaryDirectory() as fresh:
            main([a.lab, fresh])
            names = {os.path.basename(p) for p in glob.glob(os.path.join(fresh, "*.md"))}
            names |= {os.path.basename(p) for p in glob.glob(os.path.join(a.wiki, "*.md"))}
            stale = sorted(n for n in names if read(os.path.join(fresh, n)) != read(os.path.join(a.wiki, n)))
        for n in stale:
            print("out of date:", os.path.join(a.wiki, n))
        print("%s: %s" % (a.wiki, "regenerate it" if stale else "up to date"))
        return 1 if stale else 0
    docs = os.path.join(a.lab, "docs")
    texs = [t for t in glob.glob(os.path.join(docs, "*.tex")) if "_solution" not in t]
    if len(texs) != 1:
        sys.exit("expected one handout in %s, found %s" % (docs, texs))
    name = os.path.splitext(os.path.basename(texs[0]))[0]
    repo = remote(a.lab)
    branch = subprocess.run(["git", "-C", a.lab, "branch", "--show-current"], capture_output=True,
                            text=True).stdout.strip() or "master"
    pdf = "https://github.com/%s/blob/%s/docs/%s.pdf" % (repo, branch, name)
    aux, work = typeset(docs, name)
    try:
        wiki = Wiki(texs[0], aux, repo, pdf, docs)
        wiki.blocks = code_lines(a.lab)
        wiki.blob = "https://github.com/%s/blob/%s" % (repo, branch)
        pages, sidebar = wiki.pages()
        os.makedirs(a.wiki, exist_ok=True)
        old = {os.path.basename(p) for p in glob.glob(os.path.join(a.wiki, "*.md"))} - {"_Sidebar.md", "_Footer.md"}
        written = set()
        for page, text in pages:
            if page == "Home":
                text = "[Handout as PDF](%s)\n\n%s" % (pdf, text)
            with open(os.path.join(a.wiki, page + ".md"), "w", encoding="utf-8") as handle:
                handle.write(text)
            written.add(page + ".md")
        for stale in old - written:
            os.remove(os.path.join(a.wiki, stale))
        with open(os.path.join(a.wiki, "_Sidebar.md"), "w", encoding="utf-8") as handle:
            handle.write("**[Home](Home)**\n\n" + "\n".join(sidebar[1:]) + "\n")
        with open(os.path.join(a.wiki, "_Footer.md"), "w", encoding="utf-8") as handle:
            handle.write("[Handout as PDF](%s) · the wiki has the same text\n" % pdf)
        images = os.path.join(a.wiki, "images")
        if os.path.isdir(images):
            shutil.rmtree(images)
        render(wiki.preamble, wiki.figures, docs, aux, images)
        for path in wiki.pictures:
            shutil.copy(os.path.join(docs, path), images)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for w in sorted(wiki.warnings):
        print("warning:", w, file=sys.stderr)
    print("%s: %d pages, %d figures" % (a.wiki, len(pages), len(wiki.figures)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
