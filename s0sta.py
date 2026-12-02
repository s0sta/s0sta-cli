#!/usr/bin/env python3
"""
s0sta — the study pages of s0sta.com in the terminal, offline.

One file: this program plus all public content (summaries, how-tos, install guides, commands, labs, notes).
The search works like the search on the site (same rules and scores as assets/js/learn.js).
Python 3.8+ and the standard library only (Ubuntu, Debian, RHEL 9/10).

  s0sta search nginx rate limit       search everything (like the site)
  s0sta howto nginx-rate-limit        one how-to        s0sta cmd nmcli      one command page
  s0sta lab rh134-18-1                one lab           s0sta note 345       one note
  s0sta book rhcsa [CHAPTER]          a summary         s0sta update         get the newest version
  s0sta                               menu

Made by Hosam Hani (s0sta). Code: https://github.com/s0sta/s0sta-cli  Content: https://s0sta.com
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unicodedata
import zipfile
from html.parser import HTMLParser

CODE_VERSION = "1.0.1"
SITE = os.environ.get("S0STA_SITE", "https://s0sta.com").rstrip("/")

# --------------------------------------------------------------------------------------------------
# Colours (off when the output is not a terminal, or with NO_COLOR / --no-color)
# --------------------------------------------------------------------------------------------------
COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"
STY = {"b": "1", "dim": "2", "i": "3", "u": "4", "code": "36", "var": "33;3", "h": "1;35", "h2": "1;36",
       "ok": "32", "root": "31", "warn": "33", "link": "34", "tag": "1;33", "num": "1;36"}


def c(text, *styles):
    if not COLOR or not styles or not text:
        return text
    return "\x1b[" + ";".join(STY[s] for s in styles if s in STY) + "m" + text + "\x1b[0m"


ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def vlen(s):
    return len(ANSI_RE.sub("", s))


def term_width():
    try:
        w = shutil.get_terminal_size((90, 24)).columns
    except Exception:
        w = 90
    return max(40, min(w, 110))


# --------------------------------------------------------------------------------------------------
# The data pack: inside this file (zipapp) or a zip/folder given by S0STA_PACK (for development)
# --------------------------------------------------------------------------------------------------
class Pack:
    def __init__(self):
        p = os.environ.get("S0STA_PACK", "")
        if not p:
            here = os.path.dirname(os.path.abspath(__file__))
            if zipfile.is_zipfile(here):
                p = here
        self.path = p
        self.z = zipfile.ZipFile(p) if p and zipfile.is_zipfile(p) else None
        self.dir = p if p and os.path.isdir(p) else ""
        self._cache = {}

    def ok(self):
        return bool(self.z or self.dir)

    def read(self, name):
        try:
            if self.z:
                return self.z.read("data/" + name)
            if self.dir:
                with open(os.path.join(self.dir, "data", name), "rb") as f:
                    return f.read()
        except (KeyError, OSError):
            return None
        return None

    def json(self, name):
        if name in self._cache:
            return self._cache[name]
        raw = self.read(name)
        v = json.loads(raw.decode("utf-8")) if raw else None
        if name in ("search.json", "notes-index.json", "site.json", "notes.json", "meta.json"):
            self._cache[name] = v
        return v


PACK = Pack()


def meta():
    return PACK.json("meta.json") or {}


# --------------------------------------------------------------------------------------------------
# Search — a port of assets/js/learn.js (norm, parse, testTerm, search). Keep the two in step.
# --------------------------------------------------------------------------------------------------
_AR = [(re.compile("[ً-ْٰـ]"), ""), (re.compile("[أإآٱ]"), "ا"),
       (re.compile("ى"), "ي"), (re.compile("ة"), "ه"), (re.compile("ؤ"), "و"),
       (re.compile("ئ"), "ي")]
_MARKS = re.compile("[̀-ͯ]")


def norm(s):
    t = str(s or "").lower()
    t = _MARKS.sub("", unicodedata.normalize("NFD", t))
    for r, to in _AR:
        t = r.sub(to, t)
    return t


FIELDS = {"in", "cat", "level", "lv", "root", "ch", "book"}
IN_ALIAS = {"c": "c", "cmd": "c", "command": "c", "commands": "c", "l": "l", "lesson": "l", "lessons": "l",
            "summary": "l", "summaries": "l", "b": "b", "lab": "b", "labs": "b", "n": "n", "note": "n", "notes": "n"}
_FLAG_RE = re.compile(r"(?:^|[\s,])(--?[A-Za-z0-9][A-Za-z0-9_.+-]*)")


def flags_of(key):
    return [m.group(1).lower() for m in _FLAG_RE.finditer(str(key))]


class Doc:
    __slots__ = ("raw", "t", "id", "ti", "n", "a", "s", "x", "g", "ct", "o", "p", "e", "k", "cc", "code", "cat", "lv", "r",
                 "ch", "bk")

    def __init__(self, d):
        self.raw = d
        self.t = d.get("t")
        self.id = str(d.get("id", ""))
        self.ti = d.get("ti", "")
        self.n = norm(self.ti)
        self.a = [norm(x) for x in (d.get("a") or [])]
        self.s = norm(d.get("s") or "")
        self.x = norm(d.get("x") or "")
        self.g = " ".join(norm(x) for x in (d.get("g") or []))
        self.ct = norm(d.get("ct") or "")
        self.o = [{"k": o[0], "t": o[1], "kn": norm(o[0]), "tn": norm(o[1]), "fl": flags_of(o[0])} for o in (d.get("o") or [])]
        self.p = [{"kn": norm(p[0]), "tn": norm(p[1])} for p in (d.get("p") or [])]
        self.e = [{"t": e[0], "tn": norm(e[0]), "cn": norm("\n".join(e[1] or []))} for e in (d.get("e") or [])]
        self.k = norm("\n".join(d.get("k") or []))
        self.cc = d.get("c") or []
        self.code = "\n".join(e["cn"] for e in self.e) if self.t == "c" else self.k
        self.cat = d.get("cat")
        self.lv = d.get("lv")
        self.r = d.get("r")
        self.ch = d.get("ch")
        self.bk = d.get("bk")


_DOCS = None


def docs():
    global _DOCS
    if _DOCS is None:
        a = (PACK.json("search.json") or {}).get("docs") or []
        b = (PACK.json("notes-index.json") or {}).get("docs") or []
        _DOCS = [Doc(d) for d in a + b]
    return _DOCS


_TOK = re.compile(r'(!?)"([^"]*)"?|(\S+)')


def parse(q):
    groups = [[]]
    for m in _TOK.finditer(q):
        quoted = m.group(2) is not None
        v = m.group(2) if quoted else m.group(3)
        neg = m.group(1) == "!"
        if not quoted and v in ("OR", "|", "||"):
            groups.append([])
            continue
        if not quoted and len(v) > 1 and v[0] == "!":
            neg, v = True, v[1:]
        if not v:
            continue
        fm = None if quoted else re.match(r"^([a-z]+):(.*)$", v, re.I)
        if fm and fm.group(1).lower() in FIELDS:
            term = {"kind": "field", "f": fm.group(1).lower(), "v": norm(fm.group(2))}
        elif quoted:
            term = {"kind": "phrase", "v": norm(v)}
        elif v[0] == "#" and len(v) > 1:
            term = {"kind": "code", "v": norm(v[1:])}
        elif v[0] == "@" and len(v) > 1:
            term = {"kind": "tool", "v": norm(v[1:])}
        elif re.match(r"^--?[A-Za-z0-9]", v):
            term = {"kind": "opt", "v": v.lower()}
        else:
            term = {"kind": "word", "v": norm(v)}
        term["neg"] = neg
        groups[-1].append(term)
    return [g for g in groups if g]


_RE_CACHE = {}


def word_re(v):
    r = _RE_CACHE.get(v)
    if r is None:
        r = re.compile(r"(?:^|[^\w])(" + re.escape(v) + ")", re.I)
        _RE_CACHE[v] = r
    return r


def has(s, v):
    return bool(s) and word_re(v).search(s) is not None


def has_p(s, v):
    return bool(s) and v in s


def opt_match(fl, v):
    if v.startswith("--"):
        return any(f == v or (f.startswith("--") and f.startswith(v)) for f in fl)
    return any(f == v or (f.startswith(v) and f[len(v):len(v) + 1] == "=") for f in fl)


def code_has_opt(code, v):
    if not code:
        return False
    if v.startswith("--"):
        return re.search(r"(^|\s)" + re.escape(v) + r"(?=[\s=]|$)", code, re.M) is not None
    letter = v[1:]
    if len(letter) != 1:
        return re.search(r"(^|\s)" + re.escape(v) + r"(?=\s|$)", code, re.M) is not None
    for m in re.finditer(r"(?:^|\s)-([a-z0-9]{1,6})(?=\s|$)", code, re.I | re.M):
        if letter in m.group(1) and not re.match(r"^[a-z]{4,}$", m.group(1)):
            return True
    return False


def test_term(d, t):
    s = 0
    k = t["kind"]
    if k == "field":
        v, f = t["v"], t["f"]
        if f == "in":
            return 1 if IN_ALIAS.get(v, v) == d.t else 0
        if f == "cat":
            return 1 if d.cat and (d.cat == v or d.cat.startswith(v)) else 0
        if f in ("level", "lv"):
            return 1 if d.lv == v else 0
        if f == "root":
            return 1 if d.t == "c" and ((v == "yes" and d.r != "no") or d.r == v) else 0
        if f == "ch":
            return 1 if str(d.ch if d.ch is not None else "") == v else 0
        if f == "book":
            return 1 if d.bk == v else 0
        return 0
    if k == "tool":
        if d.t == "c" and (d.id == t["v"] or t["v"] in d.a):
            s += 400
        if t["v"] in d.cc:
            s += 60
        elif d.t == "c" and has(d.code, t["v"]):
            s += 20
        return s
    if k == "code":
        return 30 if has(d.code, t["v"]) else 0
    if k == "opt":
        v = t["v"]
        if d.t == "c":
            for o in d.o:
                if opt_match(o["fl"], v):
                    s += 140 if v in o["fl"] else 70
            if not s and any(code_has_opt(e["cn"], v) for e in d.e):
                s += 20
        elif code_has_opt(d.k, v):
            s += 25
        return s
    v = t["v"]
    m = has_p if k == "phrase" else has
    if d.t == "c":
        if d.n == v:
            s += 1000
        elif d.n.startswith(v):
            s += 320
        elif m(d.n, v):
            s += 120
        if v in d.a:
            s += 600
        if m(d.g, v):
            s += 25
        if m(d.s, v):
            s += 40
        for o in d.o:
            if m(o["kn"], v):
                s += 45
            elif m(o["tn"], v):
                s += 12
        for p in d.p:
            if m(p["kn"], v):
                s += 30
            elif m(p["tn"], v):
                s += 10
        for e in d.e:
            if m(e["tn"], v):
                s += 18
            elif m(e["cn"], v):
                s += 9
    else:
        if m(d.n, v):
            s += 110 if d.n.startswith(v) else 80
        if m(d.s, v):
            s += 30
        if m(d.ct, v):
            s += 10
        if m(d.x, v):
            s += 8
        if m(d.k, v):
            s += 12
    return s


def search(q, scope="all"):
    groups = parse(q)
    if not groups:
        return []
    any_in = any(t["kind"] == "field" and t["f"] == "in" and not t["neg"] for g in groups for t in g)
    out = []
    for d in docs():
        if scope and scope != "all" and d.t != scope and not any_in:
            continue
        best = 0
        for g in groups:
            total, ok = 0, True
            pos = [t for t in g if not t["neg"]]
            for t in g:
                sc = test_term(d, t)
                if (sc > 0) if t["neg"] else (sc <= 0):
                    ok = False
                if not t["neg"]:
                    total += 0 if t["kind"] == "field" else sc
            if ok and (not pos or all(t["kind"] == "field" for t in pos) or total > 0):
                if not any(t["kind"] != "field" for t in pos):
                    total = 1
                if total > best:
                    best = total
        if best > 0:
            out.append((best + (5 if d.t == "c" else 0), d))
    out.sort(key=lambda x: (-x[0], x[1].ti.lower()))
    return out


# --------------------------------------------------------------------------------------------------
# HTML of the study pages → terminal text
# --------------------------------------------------------------------------------------------------
VOID = {"br", "hr", "img", "input", "meta", "link", "wbr"}
KNOWN = {"a", "b", "strong", "em", "i", "code", "var", "span", "kbd", "small", "sup", "sub", "mark", "s", "u",
         "p", "div", "ul", "ol", "li", "pre", "table", "thead", "tbody", "tr", "th", "td", "details", "summary",
         "h1", "h2", "h3", "h4", "h5", "blockquote", "button", "dl", "dt", "dd", "figure", "figcaption", "section",
         "svg", "use", "path", "br", "hr", "img", "abbr", "q", "cite", "time"}


class Node:
    __slots__ = ("tag", "cls", "kids", "text", "attrs")

    def __init__(self, tag, attrs=None, text=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.cls = (self.attrs.get("class") or "").split()
        self.kids = []
        self.text = text


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        if tag not in KNOWN:            # e.g. <file> written in a text: keep it as text
            self.handle_data(self.get_starttag_text() or "")
            return
        n = Node(tag, attrs)
        self.stack[-1].kids.append(n)
        if tag not in VOID:
            self.stack.append(n)

    def handle_startendtag(self, tag, attrs):
        if tag in KNOWN:
            self.stack[-1].kids.append(Node(tag, attrs))
        else:
            self.handle_data(self.get_starttag_text() or "")

    def handle_endtag(self, tag):
        if tag not in KNOWN:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].kids.append(Node("#text", text=data))


PLACEHOLDER = re.compile(r"\{\{[A-Za-z]:[^}]*\}\}|\{\{[A-Z]\}\}")


def _ui(m):
    key = m.group(0)[2:-2]
    if key.startswith("T:") and key != "T:copy":
        return str(((PACK.json("site.json") or {}).get("ui") or {}).get(key[2:], ""))
    return ""


def tree(s):
    t = _Tree()
    t.feed(PLACEHOLDER.sub(_ui, s or ""))
    t.close()
    return t.root


def plain(n):
    if n.tag == "#text":
        return n.text
    if n.tag in ("button", "svg"):
        return ""
    if n.tag == "br":
        return "\n"
    return "".join(plain(k) for k in n.kids)


INLINE = {"a", "b", "strong", "em", "i", "code", "var", "span", "kbd", "small", "sup", "sub", "mark", "s", "u", "abbr",
          "q", "cite", "time", "br", "#text", "img", "button", "svg", "use", "path"}


def inline_segments(n, style=()):
    """Inline content → [(text, styles)]."""
    out = []
    for k in n.kids:
        if k.tag == "#text":
            out.append((k.text, style))
        elif k.tag == "br":
            out.append(("\n", style))
        elif k.tag in ("button", "svg", "img"):
            continue
        elif k.tag in ("b", "strong"):
            out += inline_segments(k, style + ("b",))
        elif k.tag in ("em", "i", "cite"):
            out += inline_segments(k, style + ("i",))
        elif k.tag in ("code", "kbd"):
            out += inline_segments(k, style + ("code",))
        elif k.tag == "var":
            out += inline_segments(k, style + ("var",))
        else:
            out += inline_segments(k, style)
    return out


def wrap_segments(segs, width, first="", rest=""):
    """Word-wrap styled segments; returns lines (with colours)."""
    words = []           # (word, styles, space_before)
    space = False
    for text, st in segs:
        for part in re.split(r"(\s+)", text):
            if part == "":
                continue
            if part.isspace():
                if "\n" in part:
                    words.append(("\n", st, False))
                space = True
                continue
            words.append((part, st, space))
            space = False
    lines, cur, cur_len = [], first, vlen(first)
    started = False
    for w, st, sp in words:
        if w == "\n":
            lines.append(cur.rstrip())
            cur, cur_len, started = rest, vlen(rest), False
            continue
        piece = c(w, *st)
        need = len(w) + (1 if sp and started else 0)
        if started and cur_len + need > width:
            lines.append(cur.rstrip())
            cur, cur_len, started = rest, vlen(rest), False
            need = len(w)
        if started and sp:
            cur += " "
            cur_len += 1
        cur += piece
        cur_len += len(w)
        started = True
    if started or not lines:
        lines.append(cur.rstrip())
    return [l for l in lines] if any(vlen(l) for l in lines) else []


def render_term(n, indent):
    """A terminal block (div.term): prompt + command, output lines dim."""
    out = []
    head = [k for k in n.kids if k.tag == "div" and "term-h" in k.cls]
    for h in head:
        out.append(indent + c(plain(h).strip(), "dim"))
    pre = _find(n, "pre")
    if pre is None:
        return out
    lines = [k for k in _walk(pre) if k.tag == "span" and "ln" in k.cls]
    if not lines:
        for l in plain(pre).rstrip("\n").split("\n"):
            out.append(indent + "  " + c(l, "code"))
        return out
    for ln in lines:
        pr = [k for k in ln.kids if k.tag == "span" and "pr" in k.cls]
        txt = plain(ln).rstrip("\n")
        if pr:
            p = plain(pr[0])
            cmd = txt[len(p):] if txt.startswith(p) else txt
            out.append(indent + "  " + c(p, "root" if "pr-r" in pr[0].cls or p.strip() == "#" else "ok") + " " + c(cmd.lstrip(), "b"))
        elif "ln-o" in ln.cls:
            for l in txt.split("\n"):
                out.append(indent + "  " + c(l, "dim"))
        else:
            for l in txt.split("\n"):
                out.append(indent + "  " + c(l, "code"))
    return out


def _walk(n):
    for k in n.kids:
        yield k
        if k.kids:
            for x in _walk(k):
                yield x


def _find(n, tag, cls=None):
    for k in _walk(n):
        if k.tag == tag and (cls is None or cls in k.cls):
            return k
    return None


def render_table(n, indent, width):
    rows = []
    head = []
    for tr in [k for k in _walk(n) if k.tag == "tr"]:
        cells = [k for k in tr.kids if k.tag in ("td", "th")]
        if not cells:
            continue
        if all(k.tag == "th" for k in cells) and not rows and not head:
            head = [" ".join(plain(k).split()) for k in cells]
        else:
            rows.append(cells)
    out = []
    for cells in rows:
        first = " ".join(plain(cells[0]).split())
        out += wrap_segments(inline_segments(cells[0]), width, indent + c("• ", "num"), indent + "  ")
        for i, cell in enumerate(cells[1:], 1):
            label = (head[i] + ": ") if i < len(head) and head[i] else ""
            segs = [(label, ("dim",))] + inline_segments(cell) if label else inline_segments(cell)
            out += wrap_segments(segs, width, indent + "    ", indent + "      ")
        if first is not None:
            pass
    return out


BLOCK_TAGS = {"p", "div", "ul", "ol", "li", "pre", "table", "details", "summary", "h1", "h2", "h3", "h4", "h5",
              "blockquote", "dl", "dt", "dd", "figure", "figcaption", "section", "hr"}


def render_blocks(n, indent="", width=None):
    width = width or term_width()
    out = []
    buf = []           # inline nodes waiting for a paragraph

    def flush():
        if buf:
            holder = Node("p")
            holder.kids = list(buf)
            lines = wrap_segments(inline_segments(holder), width, indent, indent)
            if lines:
                out.extend(lines)
                out.append("")
            del buf[:]

    for k in n.kids:
        if k.tag in INLINE:
            buf.append(k)
            continue
        flush()
        if k.tag == "div" and "term" in k.cls:
            out += render_term(k, indent)
            out.append("")
        elif k.tag == "div" and "co" in k.cls:
            title = [x for x in k.kids if x.tag == "p" and "co-h" in x.cls]
            body = Node("div")
            body.kids = [x for x in k.kids if x not in title]
            if title:
                out.append(indent + c("▌ " + " ".join(plain(title[0]).split()), "warn", "b"))
            inner = render_blocks(body, indent + c("│ ", "warn"), width)
            out += [l for l in inner if l != ""] + [""]
        elif k.tag == "details":
            q = _find(k, "span", "qa-q")
            if q is not None:
                out += wrap_segments(inline_segments(q), width, indent + c("Q: ", "num"), indent + "   ")
                a = _find(k, "div", "qa-a")
                if a is not None:
                    out += [l for l in render_blocks(a, indent + "   ", width) if l != ""]
                out.append("")
            else:
                s = _find(k, "summary")
                if s is not None:
                    out.append(indent + c(" ".join(plain(s).split()), "b"))
                body = Node("div")
                body.kids = [x for x in k.kids if x.tag != "summary"]
                out += render_blocks(body, indent + "  ", width)
        elif k.tag in ("ul", "ol"):
            try:
                num = int(k.attrs.get("start") or 1) - 1
            except ValueError:
                num = 0
            for li in [x for x in k.kids if x.tag == "li"]:
                num += 1
                mark = (str(num) + ". ") if k.tag == "ol" else "• "
                inl = Node("p")
                inl.kids = [x for x in li.kids if x.tag in INLINE]
                rest = Node("div")
                rest.kids = [x for x in li.kids if x.tag not in INLINE]
                lines = wrap_segments(inline_segments(inl), width, indent + c(mark, "num"), indent + " " * len(mark))
                out += lines or [indent + c(mark, "num")]
                if rest.kids:
                    out += [l for l in render_blocks(rest, indent + " " * len(mark), width) if l != ""]
            out.append("")
        elif k.tag == "table":
            out += render_table(k, indent, width)
            out.append("")
        elif k.tag == "pre":
            for l in plain(k).rstrip("\n").split("\n"):
                out.append(indent + "  " + c(l, "code"))
            out.append("")
        elif k.tag in ("h1", "h2", "h3", "h4", "h5"):
            out.append(indent + c(" ".join(plain(k).split()), "h2"))
            out.append("")
        elif k.tag == "hr":
            out.append(indent + c("─" * min(40, width - len(indent)), "dim"))
        elif k.tag in ("dt",):
            out += wrap_segments(inline_segments(k), width, indent + c("", "b"), indent)
        elif k.tag in ("dd",):
            out += wrap_segments(inline_segments(k), width, indent + "    ", indent + "    ")
        elif k.tag == "p":
            lines = wrap_segments(inline_segments(k), width, indent, indent)
            if lines:
                out += lines + [""]
        else:   # div, section, blockquote, figure, tbody, li outside a list …
            out += render_blocks(k, indent, width)
    flush()
    # no double empty lines
    clean = []
    for l in out:
        if l == "" and clean and clean[-1] == "":
            continue
        clean.append(l)
    return clean


def html_lines(s, indent="", width=None):
    return render_blocks(tree(s), indent, width)


# --------------------------------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------------------------------
def heading(text, level=1):
    w = term_width()
    if level == 1:
        return [c(text, "h"), c("═" * min(w, max(len(text), 20)), "dim"), ""]
    return [c(text, "h2"), c("─" * min(w, max(len(text), 12)), "dim"), ""]


def site_url(path):
    return SITE + "/" + path.lstrip("/")


def book_info(bk):
    for b in (PACK.json("site.json") or {}).get("books", []):
        if b.get("id") == bk:
            return b
    return None


def book_chapters(bk):
    b = book_info(bk) or {}
    out = []
    for part in b.get("parts") or []:
        for ch in part.get("chapters") or []:
            out.append((part.get("title", ""), ch))
    return out


def page_chapter(bk, slug):
    d = PACK.json("ch/%s/%s.json" % (bk, slug))
    if not d:
        return None, {}
    L = []
    L += heading(d.get("title") or slug)
    sub = " · ".join(x for x in [d.get("book_name") or d.get("book_title") or "", ("Chapter %s" % d["ch"]) if d.get("ch") and bk not in ("howto", "install") else ""] if x)
    if sub:
        L += [c(sub, "dim"), ""]
    if d.get("intro"):
        L += html_lines(d["intro"])
    marks = {}
    for les in d.get("lessons") or []:
        t = "%s. %s" % (les.get("n", ""), les.get("title", "")) if bk not in ("howto",) else les.get("title", "")
        marks[les.get("id")] = t
        L += heading(t, 2)
        if les.get("idea_plain"):
            L += wrap_segments([(les["idea_plain"], ("i",))], term_width()) + [""]
        L += html_lines(les.get("html") or "")
    path = {"howto": "how-to/", "install": "install/"}.get(bk, "summary/%s/" % bk)
    L += [c("Online: " + site_url(path + slug + "/"), "dim")]
    return L, marks


def page_command(name):
    d = PACK.json("cmd/%s.json" % name)
    if not d:
        return None
    L = heading(d.get("title") or name)
    L += wrap_segments([(d.get("summary") or "", ("b",))], term_width()) + [""]
    info = [x for x in ["package: " + d["pkg"] if d.get("pkg") else "", "category: " + d.get("cat", ""), "level: " + d.get("level", ""),
                        ("needs root: " + d["root"]) if d.get("root") else ""] if x]
    L += [c(" · ".join(info), "dim"), ""]
    if d.get("syntax_plain"):
        L += heading("Syntax", 2) + ["  " + c(s, "code") for s in d["syntax_plain"]] + [""]
    if d.get("about"):
        L += heading("About", 2) + html_lines(d["about"])
    for title, key in (("Options", "options"), ("Parts", "parts"), ("Files", "files")):
        groups = d.get(key) or []
        if not any(g.get("rows") for g in groups):
            continue
        L += heading(title, 2)
        for g in groups:
            if g.get("title"):
                L += [c(g["title"], "b"), ""]
            for r in g.get("rows") or []:
                L += ["  " + c(r.get("key", ""), "code")]
                L += wrap_segments(inline_segments(tree(r.get("html") or "")), term_width(), "      ", "      ")
            L.append("")
    if d.get("examples"):
        L += heading("Examples", 2)
        for i, e in enumerate(d["examples"], 1):
            L += [c("%d. %s" % (i, e.get("title_plain") or e.get("title", "")), "b")]
            L += html_lines(e.get("html") or "")
    for title, key in (("Watch out", "watch"), ("Tips", "tips"), ("Exit codes", "exit")):
        if d.get(key):
            L += heading(title, 2) + html_lines(d[key])
    if d.get("see"):
        L += [c("See also: ", "b") + ", ".join(str(x.get("name", x) if isinstance(x, dict) else x) for x in d["see"]), ""]
    L += [c("Online: " + site_url("commands/%s/" % name), "dim")]
    return L


def page_lab(lid, solution=True):
    d = PACK.json("lab/%s.json" % lid)
    if not d:
        return None
    L = heading("Lab %s — %s" % (d.get("num", ""), d.get("title", "")))
    L += [c("level: %s · about %s minutes · %s" % (d.get("level", ""), d.get("time", ""), d.get("book", "")), "dim"), ""]
    for title, key in (("Goal", "goal"), ("Before you start", "before"), ("Tasks", "tasks"), ("Check your work", "check"),
                       ("Hints", "hints")):
        if d.get(key):
            L += heading(title, 2) + html_lines(d[key])
    if d.get("solution"):
        if solution:
            L += heading("Solution", 2) + html_lines(d["solution"])
        else:
            L += [c("Solution: s0sta lab %s --solution" % lid, "dim"), ""]
    L += [c("Online: " + site_url("labs/%s/" % lid), "dim")]
    return L


def real_notes():
    out = []
    for n in (PACK.json("notes.json") or {}).get("notes") or []:
        if set(n.get("sections") or []) & {"it", "devsecops"}:
            out.append(n)
    return out


def find_note(key):
    key = str(key).lower().lstrip("p")
    for n in real_notes():
        if str(n.get("n")) == key or n.get("slug") == key or n.get("id") == "p" + key:
            return n
    return None


def md_lines(md):
    """Light Markdown → terminal (notes)."""
    L, w, in_code = [], term_width(), False
    for raw in (md or "").split("\n"):
        if raw.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            L.append("  " + c(raw, "code"))
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", raw)
        if m:
            L += ([c(m.group(2), "h")] if len(m.group(1)) == 1 else [c(m.group(2), "h2")]) + [""]
            continue
        segs, pos = [], 0
        for mm in re.finditer(r"`([^`]+)`|\*\*([^*]+)\*\*", raw):
            segs.append((raw[pos:mm.start()], ()))
            segs.append((mm.group(1), ("code",)) if mm.group(1) is not None else (mm.group(2), ("b",)))
            pos = mm.end()
        segs.append((raw[pos:], ()))
        lm = re.match(r"^(\s*)([-*]|\d+\.)\s+", raw)
        if lm:
            mark = lm.group(2) + " "
            segs[0] = (segs[0][0][lm.end():], segs[0][1])
            L += wrap_segments(segs, w, lm.group(1) + c(mark, "num"), lm.group(1) + " " * len(mark))
        elif raw.strip() == "":
            if L and L[-1] != "":
                L.append("")
        else:
            L += wrap_segments(segs, w)
    return L


def page_note(n):
    L = md_lines(n.get("md") or "")
    tags = " ".join("#" + t for t in (n.get("tags") or []))
    L += ["", c("Note %s · %s · %s" % (n.get("n"), n.get("topic", ""), tags), "dim")]
    sec = "it" if "it" in (n.get("sections") or []) else "devsecops"
    L += [c("Online: " + site_url("%s/notes/%s/" % (sec, n.get("slug", ""))), "dim")]
    return L


# --------------------------------------------------------------------------------------------------
# Output: pager when the page is longer than the screen
# --------------------------------------------------------------------------------------------------
NO_PAGER = False


def show(lines, jump=None):
    text = "\n".join(lines).rstrip() + "\n"
    rows = shutil.get_terminal_size((90, 24)).lines
    if NO_PAGER or not sys.stdout.isatty() or len(lines) < rows - 1:
        sys.stdout.write(text)
        return
    pager = shutil.which("less")
    if pager:
        args = [pager, "-R", "-F", "-X"]
        if jump:
            args += ["-p", re.escape(ANSI_RE.sub("", jump)[:50])]
        try:
            p = subprocess.Popen(args, stdin=subprocess.PIPE)
            p.communicate(text.encode("utf-8", "replace"))
            return
        except (OSError, BrokenPipeError):
            pass
    more = shutil.which("more")
    if more:
        try:
            p = subprocess.Popen([more], stdin=subprocess.PIPE)
            p.communicate(ANSI_RE.sub("", text).encode("utf-8", "replace"))
            return
        except (OSError, BrokenPipeError):
            pass
    sys.stdout.write(text)


# --------------------------------------------------------------------------------------------------
# Search results and opening a result
# --------------------------------------------------------------------------------------------------
KIND = {"c": "cmd", "l": "page", "b": "lab", "n": "note"}


def label(d, width=200):
    """One result line: [kind] title (› lesson), shortened to the width before it gets colours."""
    if d.t == "l":
        bk = d.bk or ""
        tag = "[" + {"howto": "how-to", "install": "install"}.get(bk, bk) + "] "
        ct = d.raw.get("ct") or ""
        main, tail = (ct, " › " + d.ti) if ct else (d.ti, "")
    else:
        tag, main, tail = "[" + KIND.get(d.t, d.t) + "] ", d.ti, ""
    room = max(10, width - len(tag))
    if len(main) + len(tail) > room:
        if len(main) >= room - 1:
            main, tail = main[:room - 1] + "…", ""
        else:
            tail = tail[:room - len(main) - 1] + "…"
    return c(tag.rstrip(), "tag") + " " + main + c(tail, "dim")


def open_doc(d):
    if d.t == "c":
        return show(page_command(d.id) or ["Not found: " + d.id])
    if d.t == "b":
        return show(page_lab(d.id) or ["Not found: " + d.id])
    if d.t == "n":
        n = find_note(d.id)
        return show(page_note(n) if n else ["Not found: " + d.id])
    base, _, lesson = d.id.partition("#")
    bk, _, slug = base.partition("/")
    lines, marks = page_chapter(bk, slug)
    if not lines:
        return show(["Not found: " + d.id])
    show(lines, jump=marks.get(lesson))


def ask(prompt):
    try:
        return input(prompt)
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def cmd_search(q, scope="all", limit=20, pick=True):
    res = search(q, scope)
    if not res:
        print("No results for: " + q)
        return
    shown = res[:limit]
    w = term_width()
    for i, (score, d) in enumerate(shown, 1):
        print(c("%3d " % i, "num") + label(d, w - 4))
        snip = d.raw.get("s") or ""
        if snip:
            print("     " + c(textwrap.shorten(snip, width=max(20, w - 6), placeholder="…"), "dim"))
    if len(res) > limit:
        print(c("… %d more. Use --limit %d to see more." % (len(res) - limit, len(res)), "dim"))
    if not pick or not sys.stdin.isatty() or not sys.stdout.isatty():
        return
    while True:
        a = ask(c("Open which number? (Enter = done) ", "b"))
        if not a:
            return
        if a.strip().isdigit() and 1 <= int(a) <= len(shown):
            open_doc(shown[int(a) - 1][1])
        else:
            return cmd_search(a.strip(), scope, limit, pick)


# --------------------------------------------------------------------------------------------------
# Lists
# --------------------------------------------------------------------------------------------------
def list_book(bk):
    b = book_info(bk)
    if not b:
        return None
    L = heading(b.get("title") or bk)
    last = None
    for part, ch in book_chapters(bk):
        if part != last and part:
            L += ["", c(part, "b")]
            last = part
        L.append("  " + c("%4s" % ch.get("ch", ""), "num") + "  " + ch.get("title", "") + c("   " + ch.get("slug", ""), "dim"))
    return L


def resolve_chapter(bk, key):
    key = str(key)
    for _, ch in book_chapters(bk):
        if key == str(ch.get("ch")) or key == ch.get("slug"):
            return ch.get("slug")
    return key


def list_commands(cat=None):
    s = PACK.json("site.json") or {}
    cats = {x["id"]: x["title"] for x in s.get("cats", [])}
    L = heading("Commands (%d)" % len(s.get("commands", [])))
    by = {}
    for cm in s.get("commands", []):
        if cat and cm.get("cat") != cat:
            continue
        by.setdefault(cm.get("cat", ""), []).append(cm)
    for k in [x["id"] for x in s.get("cats", [])]:
        if k not in by:
            continue
        L += ["", c(cats.get(k, k) + "  (" + k + ")", "b")]
        for cm in by[k]:
            L.append("  " + c("%-18s" % cm["name"], "code") + " " + textwrap.shorten(cm.get("summary", ""), width=max(20, term_width() - 22), placeholder="…"))
    return L


def list_labs():
    s = PACK.json("site.json") or {}
    L = heading("Labs (%d)" % len(s.get("labs", [])))
    for lb in s.get("labs", []):
        L.append("  " + c("%-24s" % lb["id"], "code") + " " + lb.get("title", "") + c("  (" + lb.get("level", "") + ")", "dim"))
    return L


def list_books():
    s = PACK.json("site.json") or {}
    L = heading("Summaries and guides")
    for b in s.get("books", []):
        L.append("  " + c("%-26s" % b["id"], "code") + " " + (b.get("short") or b.get("title", "")) + c("  (" + str(b.get("n_chapters", "")) + ")", "dim"))
    L += ["", c("Open one: s0sta book ID   ·   one chapter: s0sta book ID CHAPTER", "dim")]
    return L


def list_notes(q=None):
    notes = real_notes()
    if q:
        res = search(q + " in:notes")
        ids = [d.id for _, d in res]
        by = {n["id"]: n for n in notes}
        notes = [by[i] for i in ids if i in by]
    L = heading("Notes (%d)" % len(notes))
    for n in notes:
        L.append("  " + c("%5s" % n.get("n"), "num") + "  " + n.get("title", "") + c("  · " + n.get("topic", ""), "dim"))
    return L


# --------------------------------------------------------------------------------------------------
# Update
# --------------------------------------------------------------------------------------------------
def self_path():
    here = os.path.dirname(os.path.abspath(__file__))
    return here if zipfile.is_zipfile(here) else None


def _open(url, timeout):
    """urlopen with a second try for networks that drop a big TLS hello.

    OpenSSL 3.5+ sends a post-quantum key share (about 1.5 KB). Some servers and firewalls close the connection
    without an answer ("unexpected eof"). The second try offers only X25519 (a small hello), like curl --curves X25519.
    """
    import ssl
    import urllib.request
    try:
        return urllib.request.urlopen(url, timeout=timeout)
    except Exception as first:
        try:
            ctx = ssl.create_default_context()
            ctx.set_ecdh_curve("X25519")
        except Exception:
            raise first
        return urllib.request.urlopen(url, timeout=timeout, context=ctx)


def cmd_update(force=False):
    me = self_path()
    if not me:
        print("This copy is not the one-file program (s0sta.pyz). Download it from " + SITE + "/cli/")
        return 1
    try:
        with _open(SITE + "/cli/version.json", 20) as r:
            info = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print("No connection to " + SITE + " (" + str(e) + "). Without internet: copy the new s0sta file to this server (scp).")
        return 1
    have = meta().get("version", "")
    if info.get("version") == have and not force:
        print("Up to date (version %s)." % have)
        return 0
    folder = os.path.dirname(me)
    if not os.access(folder, os.W_OK) or not os.access(me, os.W_OK):
        print("Cannot write %s. Run: sudo s0sta update" % me)
        return 1
    print("Downloading version %s (%s MB) …" % (info.get("version"), round(info.get("size", 0) / 1048576, 1)))
    fd, tmp = tempfile.mkstemp(prefix=".s0sta-", dir=folder)
    try:
        h = hashlib.sha256()
        with os.fdopen(fd, "wb") as f, _open(SITE + info.get("url", "/cli/s0sta"), 120) as r:
            while True:
                b = r.read(65536)
                if not b:
                    break
                h.update(b)
                f.write(b)
        if h.hexdigest() != info.get("sha256"):
            raise ValueError("the checksum does not match")
        if not zipfile.is_zipfile(tmp):
            raise ValueError("the file is not complete")
        os.chmod(tmp, 0o755)
        os.replace(tmp, me)
    except Exception as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        print("Update failed: %s. Your old version still works." % e)
        return 1
    print("Done: version %s." % info.get("version"))
    return 0


# --------------------------------------------------------------------------------------------------
# Menu (no arguments)
# --------------------------------------------------------------------------------------------------
def menu():
    m = meta()
    print(c("s0sta", "h") + c("  — the study pages of s0sta.com, offline", "dim"))
    print(c("version %s · built %s · %s" % (m.get("version", "?"), m.get("built", "?"), SITE), "dim"))
    items = [("Search everything", None), ("How-to guides", "howto"), ("Install guides", "install"), ("Commands", "cmds"),
             ("Labs", "labs"), ("Summaries (courses and books)", "books"), ("Notes", "notes")]
    while True:
        print()
        for i, (t, _) in enumerate(items, 1):
            print("  " + c(str(i), "num") + "  " + t)
        print("  " + c("q", "num") + "  quit")
        a = ask(c("Choose (or type words to search): ", "b"))
        if a is None or a.strip().lower() in ("q", "quit", "exit"):
            return
        a = a.strip()
        if not a:
            continue
        if not (a.isdigit() and 1 <= int(a) <= len(items)):
            cmd_search(a)
            continue
        key = items[int(a) - 1][1]
        if key is None:
            q = ask(c("Search: ", "b"))
            if q:
                cmd_search(q)
        elif key in ("howto", "install"):
            show(list_book(key) or [])
            k = ask(c("Number or name to open (Enter = back): ", "b"))
            if k:
                lines, _ = page_chapter(key, resolve_chapter(key, k.strip()))
                show(lines or ["Not found: " + k])
        elif key == "cmds":
            show(list_commands())
            k = ask(c("Command to open (Enter = back): ", "b"))
            if k:
                show(page_command(k.strip()) or ["Not found: " + k])
        elif key == "labs":
            show(list_labs())
            k = ask(c("Lab id to open (Enter = back): ", "b"))
            if k:
                show(page_lab(k.strip()) or ["Not found: " + k])
        elif key == "books":
            show(list_books())
            k = ask(c("Book id (Enter = back): ", "b"))
            if k:
                bk = k.strip()
                show(list_book(bk) or ["Not found: " + bk])
                ch = ask(c("Chapter number (Enter = back): ", "b"))
                if ch:
                    lines, _ = page_chapter(bk, resolve_chapter(bk, ch.strip()))
                    show(lines or ["Not found"])
        elif key == "notes":
            q = ask(c("Search the notes (Enter = list all): ", "b"))
            show(list_notes(q.strip() if q else None))
            k = ask(c("Note number to open (Enter = back): ", "b"))
            if k:
                n = find_note(k.strip())
                show(page_note(n) if n else ["Not found: " + k])


# --------------------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------------------
HELP = """s0sta %s — the study pages of s0sta.com in the terminal, offline.

  s0sta search WORDS        search everything (same rules as the site)
         "exact phrase"  !word (not)  a OR b  #code  @tool  -opt  in:cmd|lessons|labs|notes
         book:howto|install|rhcsa|…  cat:network  level:rhcsa  ch:12
  s0sta howto [NAME|NUMBER]  how-to guides           s0sta install [NAME]   install guides
  s0sta cmd [NAME|CATEGORY]  command pages           s0sta lab [ID] [--no-solution]
  s0sta book [ID [CHAPTER]]  summaries of courses and books
  s0sta note [NUMBER|WORDS]  notes                   s0sta info      version and counts
  s0sta update               newest version (needs internet; else copy the file with scp)
  s0sta                      menu

  Options: --no-color  --no-pager  --limit N
"""


def main(argv=None):
    global COLOR, NO_PAGER
    args = list(sys.argv[1:] if argv is None else argv)
    if "--no-color" in args:
        COLOR = False
        args.remove("--no-color")
    if "--no-pager" in args:
        NO_PAGER = True
        args.remove("--no-pager")
    limit = 20
    if "--limit" in args:
        i = args.index("--limit")
        try:
            limit = int(args[i + 1])
            del args[i:i + 2]
        except (IndexError, ValueError):
            del args[i]
    if args and args[0] in ("-h", "--help", "help"):
        print(HELP % CODE_VERSION)
        return 0
    if args and args[0] in ("-V", "--version", "version"):
        m = meta()
        print("s0sta %s (content %s, built %s)" % (CODE_VERSION, m.get("version", "?"), m.get("built", "?")))
        return 0
    if not PACK.ok():
        print("No content found. Download the full program: " + SITE + "/cli/")
        return 1
    if not args:
        if sys.stdin.isatty() and sys.stdout.isatty():
            menu()
            return 0
        print(HELP % CODE_VERSION)
        return 0
    cmd, rest = args[0], args[1:]
    if cmd in ("search", "s", "find"):
        if not rest:
            print("Usage: s0sta search WORDS")
            return 2
        cmd_search(" ".join(rest), limit=limit)
    elif cmd in ("howto", "how-to", "install"):
        bk = "install" if cmd == "install" else "howto"
        if not rest:
            show(list_book(bk))
        else:
            slug = resolve_chapter(bk, " ".join(rest))
            lines, _ = page_chapter(bk, slug)
            if not lines:
                print("Not found. Searching …")
                cmd_search(" ".join(rest) + " book:" + bk, limit=limit)
            else:
                show(lines)
    elif cmd in ("cmd", "command", "commands", "cmds"):
        if not rest:
            show(list_commands())
        else:
            p = page_command(rest[0])
            if p:
                show(p)
            elif any(x["id"] == rest[0] for x in (PACK.json("site.json") or {}).get("cats", [])):
                show(list_commands(rest[0]))
            else:
                print("No command page '%s'. Searching …" % rest[0])
                cmd_search("@" + rest[0], limit=limit)
    elif cmd in ("lab", "labs"):
        if not rest:
            show(list_labs())
        else:
            p = page_lab(rest[0], solution="--no-solution" not in rest)
            show(p) if p else print("No lab '%s'. Try: s0sta lab" % rest[0])
    elif cmd in ("book", "books", "summary"):
        if not rest:
            show(list_books())
        elif len(rest) == 1:
            p = list_book(rest[0])
            show(p) if p else print("No book '%s'. Try: s0sta book" % rest[0])
        else:
            lines, _ = page_chapter(rest[0], resolve_chapter(rest[0], rest[1]))
            show(lines) if lines else print("Not found.")
    elif cmd in ("note", "notes"):
        if not rest:
            show(list_notes())
        else:
            n = find_note(rest[0]) if len(rest) == 1 else None
            show(page_note(n)) if n else show(list_notes(" ".join(rest)))
    elif cmd == "info":
        m = meta()
        print("s0sta %s · content %s · built %s" % (CODE_VERSION, m.get("version", "?"), m.get("built", "?")))
        for k, v in sorted((m.get("counts") or {}).items()):
            print("  %-10s %s" % (k, v))
        print("  file       " + (self_path() or PACK.path))
    elif cmd == "update":
        return cmd_update(force="--force" in rest)
    else:
        cmd_search(" ".join(args), limit=limit)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        sys.exit(0)
    except KeyboardInterrupt:
        print()
        sys.exit(130)
