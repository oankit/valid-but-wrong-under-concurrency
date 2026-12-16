"""Build the 5-minute presentation deck in the CS854 slide style.

  python slides/build_slides.py <path-to-CS854_final_presentation.pptx>

Keeps the template's title and thank-you slides (Waterloo stripe, logo, Georgia), deletes the
rest, and draws every content slide with native shapes, tables and charts. Speaker notes hold
the narration script. Numbers come from results/.
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "slides" / "valid-but-wrong-presentation.pptx"
FONT, MONO = "Georgia", "Courier New"

# CS854 palette
BLACK, GOLD, CREAM, GRAY = "000000", "F7C844", "FFF8E5", "E6E6E6"
BLUE, BLUE_D, ORANGE, ORANGE_L, ORANGE_D = "B5CBE6", "2F5597", "E2853A", "F0C9A6", "A0522D"
OK_BG, OK_TX, BAD_BG, BAD_TX = "D7EDD9", "1B5E20", "F8D0CC", "B71C1C"
MID = "555555"
GEN_COL = {"AWARE": "E2853A", "CONC": "5B7DB1", "EXH": "9E9E9E", "SEQ": "F2C21B"}


def rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h)


# ---------------------------------------------------------------- data
def kill_tables() -> tuple[dict, dict]:
    """Mean kill rate per generator and budget from results/, on the cohorts in
    results/cohorts.json (two SEQ runs come from phase6/results)."""
    import csv
    import json
    import statistics as st
    from collections import defaultdict
    coh = json.loads((ROOT / "results/cohorts.json").read_text(encoding="utf-8"))

    def curves(d: Path, units: list) -> dict:
        kills = defaultdict(list)
        for p in d.glob("*__*.csv"):
            for r in csv.DictReader(p.open(encoding="utf-8")):
                if r["unit"] in units:
                    kills[(r["unit"], r["gen"])].append(int(r["first_kill"]) if r["first_kill"] else None)
        for u in units:
            if not kills[(u, "SEQ")]:
                f = ROOT / "phase6/results" / f"{u}__SEQ.csv"
                kills[(u, "SEQ")] = [int(r["first_kill"]) if r["first_kill"] else None
                                     for r in csv.DictReader(f.open(encoding="utf-8")) if r["unit"] == u]
        return {g: [st.mean(sum(k is not None and k <= b for k in kills[(u, g)]) / len(kills[(u, g)])
                            for u in units) for b in (10, 20, 40, 80, 160, 320)]
                for g in ("AWARE", "CONC", "EXH", "SEQ")}
    return curves(ROOT / "results/results-h2", coh["h2"]), curves(ROOT / "results/results-h3", coh["h3"])


# ---------------------------------------------------------------- helpers
class Deck:
    def __init__(self, template: Path):
        self.prs = Presentation(str(template))
        slides = list(self.prs.slides)
        text = lambda s: " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)
        self.title_slide = slides[0]
        self.thanks = next(s for s in slides if "Thank you" in text(s))
        self.header = [copy.deepcopy(sh._element) for sh in slides[0].shapes if sh.name.startswith("!!hdr")]
        self.slnum = copy.deepcopy(next(sh._element for sh in slides[6].shapes if sh.name.startswith("Slide Number")))
        self.blank = slides[1].slide_layout
        keep = {self.title_slide.slide_id, self.thanks.slide_id}
        lst = self.prs.slides._sldIdLst
        for sid in list(lst):
            if int(sid.get("id")) not in keep:
                self.prs.part.drop_rel(sid.get(qn("r:id")))
                lst.remove(sid)

    def new(self, title: str):
        s = self.prs.slides.add_slide(self.blank)
        for ph in list(s.placeholders):
            ph._element.getparent().remove(ph._element)
        tree = s.shapes._spTree
        for el in self.header:
            tree.append(copy.deepcopy(el))
        tree.append(copy.deepcopy(self.slnum))
        text(s, 0.32, 0.55, 12.69, 0.62, title, size=30, bold=True, name="!!title")
        return s

    def finish(self):
        lst = self.prs.slides._sldIdLst
        for sid in list(lst):
            if int(sid.get("id")) == self.thanks.slide_id:
                lst.remove(sid)
                lst.append(sid)
        self.prs.save(str(OUT))


def _run(p, txt, size, bold, color, font, italic=False):
    r = p.add_run()
    r.text = txt
    f = r.font
    f.name, f.size, f.bold, f.italic = font, Pt(size), bold, italic
    f.color.rgb = rgb(color)
    return r


def text(s, x, y, w, h, paras, size=18, bold=False, color=BLACK, align="l", anchor="t",
         font=FONT, bullets=False, space=6, italic=False, margin=0.05, name=None):
    """paras: str, or list of paragraphs; a paragraph is str or list of (text, {opts}) runs."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", Inches(margin))
    if isinstance(paras, str):
        paras = [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        p.space_after = Pt(space)
        runs = [(para, {})] if isinstance(para, str) else para
        for t, o in runs:
            _run(p, t, o.get("size", size), o.get("bold", bold), o.get("color", color), o.get("font", font),
                 o.get("italic", italic))
        if bullets:
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(Inches(0.28)))
            pPr.set("indent", str(-Inches(0.28)))
            bu = pPr.makeelement(qn("a:buChar"), {"char": "•"})
            pPr.append(bu)
    return tb


def box(s, x, y, w, h, fill=None, line=BLACK, lw=1.0, shape=MSO_SHAPE.RECTANGLE, name=None):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        sh.name = name
    sh.shadow.inherit = False
    if fill:
        sh.fill.solid()
        sh.fill.fore_color.rgb = rgb(fill)
    else:
        sh.fill.background()
    if line:
        sh.line.color.rgb = rgb(line)
        sh.line.width = Pt(lw)
    else:
        sh.line.fill.background()
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        sh.adjustments[0] = 0.18
    return sh


def card(s, x, y, w, h, head, body, fill=CREAM, head_size=20, body_size=16, align="l"):
    box(s, x, y, w, h, fill)
    text(s, x + 0.15, y + 0.1, w - 0.3, 0.5, head, size=head_size, bold=True, align=align)
    if body:
        text(s, x + 0.15, y + 0.6, w - 0.3, h - 0.7, body, size=body_size, align=align)


def chip(s, x, y, w, h, label, bg, fg, size=14, name=None):
    box(s, x, y, w, h, bg, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, name=name)
    text(s, x, y, w, h, label, size=size, bold=True, color=fg, align="c", anchor="m", margin=0.02,
         name=name and name + "_t")


def arrow(s, x1, y1, x2, y2, color="404040", w=1.75, name=None):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    if name:
        c.name = name
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
    return c


def call(s, msg):
    box(s, 0.32, 6.05, 12.69, 0.9, BLACK, line=None, name="!!call")
    text(s, 0.55, 6.05, 12.25, 0.9, msg, size=24, bold=True, color=GOLD, align="c", anchor="m", name="!!call_t")


MORPH = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
         '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
         '<p:transition xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" spd="slow">'
         '<p159:morph option="byObject"/></p:transition></mc:Choice><mc:Fallback>'
         '<p:transition xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" spd="slow">'
         '<p:fade/></p:transition></mc:Fallback></mc:AlternateContent>')


def morph(s):
    """Morph transition into this slide (as in the CS854 deck): shapes with the same !!name move."""
    from lxml import etree
    el = etree.fromstring(MORPH)
    sld = s._element
    clr = sld.find(qn("p:clrMapOvr"))
    if clr is not None:
        clr.addnext(el)
    else:
        sld.find(qn("p:cSld")).addnext(el)


def notes(s, script: str):
    s.notes_slide.notes_text_frame.text = script


def cell_style(cell, txt, size=15, bold=False, fill="FFFFFF", align="l", color=BLACK):
    cell.fill.solid()
    cell.fill.fore_color.rgb = rgb(fill)
    cell.margin_left = cell.margin_right = Inches(0.08)
    cell.margin_top = cell.margin_bottom = Inches(0.04)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = cell.text_frame
    tf.paragraphs[0].text = ""
    p = tf.paragraphs[0]
    p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
    _run(p, txt, size, bold, color, FONT)
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        ln = tcPr.makeelement(qn(tag), {"w": str(Pt(0.75)), "cap": "flat", "cmpd": "sng"})
        sf = ln.makeelement(qn("a:solidFill"), {})
        sf.append(sf.makeelement(qn("a:srgbClr"), {"val": "000000"}))
        ln.append(sf)
        tcPr.insert(0, ln) if False else tcPr.append(ln)


def set_title_text(shape, lines: list[tuple[str, float, bool]]):
    tf = shape.text_frame
    p0 = tf.paragraphs[0]
    proto = copy.deepcopy(p0.runs[0]._r) if p0.runs else None
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    for r in list(p0.runs):
        r._r.getparent().remove(r._r)
    for i, (t, size, bold) in enumerate(lines):
        p = p0 if i == 0 else tf.add_paragraph()
        r = p.add_run()
        if proto is not None:
            r._r.insert(0, copy.deepcopy(proto.find(qn("a:rPr"))))
        r.text = t
        r.font.size, r.font.bold, r.font.name = Pt(size), bold, FONT


# ---------------------------------------------------------------- slides
def build(template: Path) -> None:
    d = Deck(template)
    h2, h3 = kill_tables()

    # 1. title (template slide)
    sh = {x.name: x for x in d.title_slide.shapes}
    set_title_text(sh["!!s_t1"], [("Valid but Wrong Under Concurrency", 40, True),
                                  ("Testing Temporal Safety Policies for AI Agents", 26, False)])
    set_title_text(sh["!!s_dt"], [("12/15/2026", 20, True)])
    set_title_text(sh["!!s_au"], [("Omar Ankit", 24, False), ("", 12, False), ("ECE 750T – Fall 2026", 24, False)])
    notes(d.title_slide, "Hi, I'm Omar. AI agents now pay invoices and delete records, and safety policies decide which calls they may make. I tested whether those policies still hold when agents make calls in parallel.")

    # 2. motivation
    s = d.new("Agents act through guarded tools")
    card(s, 0.6, 1.55, 3.6, 1.75, "English rule", [[("“One payout per approval.”", {"italic": True})]], body_size=20)
    arrow(s, 4.25, 2.42, 4.8, 2.42)
    box(s, 4.85, 1.55, 3.6, 1.75, CREAM)
    text(s, 5.0, 1.65, 3.3, 0.5, "Temporal policy", size=20, bold=True)
    text(s, 5.0, 2.2, 3.3, 1.0, ["permit payout when temporal {", "  no payout since approval }"],
         size=13, font=MONO, space=0)
    arrow(s, 8.5, 2.42, 9.05, 2.42)
    box(s, 9.1, 1.55, 3.6, 1.75, GRAY)
    text(s, 9.25, 1.65, 3.3, 0.5, "Validator", size=20, bold=True)
    text(s, 9.25, 2.2, 3.3, 1.0, [[("✓ ", {"color": OK_TX, "bold": True}), ("well formed, types check", {})]], size=17)
    text(s, 0.6, 3.75, 12.1, 2.0, [
        [("Teams guard money-moving tools with ", {}), ("temporal policies", {"bold": True}),
         (": allow a call based on what happened before it (AWS Dogwood).", {})],
        [("AWS drafts these policies from English with an LLM, and warns that validation does ", {}),
         ("not", {"bold": True}), (" confirm they mean what the author intended.", {})],
        [("Agents also make ", {}), ("parallel", {"bold": True}), (" tool calls. Does the policy still hold then?", {})],
    ], size=19, bullets=True, space=10)
    call(s, "A validator pass is a proxy: it checks form only.")
    notes(s, "Agents now approve claims and pay invoices, so policies limit what they can do. Many of these rules are temporal: they look back at earlier calls. 'One payout per approval' must remember whether the approval was already used. AWS's Dogwood writes these rules, and an LLM can draft them from English, which is what I worked on during my internship. A validator checks the policy's form, and whether it means the rule is left to the author. That is a construct-validity gap, so I audit Dogwood and red-team it with overlapping calls.")

    # 3a/3b. overlap timeline, as a morph pair: Agent 2's call slides left into overlap
    def timeline(s, overlap: bool):
        u, x0 = 0.78, 2.3
        X = lambda t: x0 + t * u
        if overlap:
            box(s, X(2), 1.75, 2 * u, 2.25, "FBE3CF", line=None, name="!!tl_shade")
            text(s, X(2) - 0.4, 4.02, 2 * u + 0.8, 0.35, "both in flight", size=14, color=ORANGE_D, align="c",
                 italic=True, name="!!tl_shade_t")
        for lane, yy, nm in (("Agent 1", 2.25, "a1"), ("Agent 2", 3.3, "a2")):
            text(s, 0.6, yy - 0.22, 1.5, 0.44, lane, size=18, anchor="m", name=f"!!tl_{nm}_lab")
        arrow(s, X(-0.4), 3.9, X(10.6), 3.9, color="8C8C8C", w=1.25, name="!!tl_axis")
        text(s, X(10.6) + 0.05, 3.73, 0.8, 0.35, "time", size=13, color=MID, name="!!tl_time")
        dm = s.shapes.add_shape(MSO_SHAPE.DIAMOND, Inches(X(0) - 0.12), Inches(3.78), Inches(0.24), Inches(0.24))
        dm.name = "!!tl_appr"
        dm.fill.solid(); dm.fill.fore_color.rgb = rgb("404040"); dm.line.fill.background(); dm.shadow.inherit = False
        text(s, X(0) - 0.6, 4.02, 1.2, 0.35, "approve", size=14, color=MID, align="c", name="!!tl_appr_t")
        b2 = (2, 5) if overlap else (5, 8)
        for (a, b), yy, nm in (((1, 4), 2.25, "a1"), (b2, 3.3, "a2")):
            box(s, X(a), yy - 0.18, (b - a) * u, 0.36, BLUE, line="5B7DB1", lw=0.75, name=f"!!tl_{nm}_bar")
            box(s, X(a) - 0.11, yy - 0.11, 0.22, 0.22, BLACK, line=None, shape=MSO_SHAPE.OVAL, name=f"!!tl_{nm}_req")
            box(s, X(b) - 0.11, yy - 0.11, 0.22, 0.22, "FFFFFF", line=BLACK, lw=1.25, shape=MSO_SHAPE.OVAL,
                name=f"!!tl_{nm}_rsp")
        text(s, X(1) - 0.6, 1.62, 1.2, 0.38, "allow", size=14, color=MID, align="c", name="!!tl_allow1")
        text(s, X(4) - 1.0, 1.62, 2.0, 0.38, "approval used", size=14, color=MID, align="c", name="!!tl_used")
        if overlap:
            chip(s, X(b2[1]) + 0.25, 3.1, 1.4, 0.4, "allow ✗", BAD_BG, BAD_TX, size=16, name="!!tl_verdict")
            msg = [[("Payout 2 starts while payout 1 is ", {}), ("in flight", {"bold": True}),
                    (". The approval still looks unused, so ", {}), ("both payouts go through.", {"bold": True})]]
        else:
            chip(s, X(b2[1]) + 0.25, 3.1, 1.4, 0.4, "deny ✓", OK_BG, OK_TX, size=16, name="!!tl_verdict")
            msg = [[("The approval is marked used when payout 1 ", {}), ("finishes", {"bold": True}),
                    (", so payout 2 is denied. ", {}), ("A sequential test passes.", {"bold": True})]]
        text(s, 0.6, 4.6, 12.1, 0.9, msg, size=20, name="!!tl_caption")
        text(s, 0.6, 5.5, 12.1, 0.4, [[("●", {}), (" request    ", {"color": MID}), ("○", {}),
             (" response: this policy marks the approval used here, at the response", {"color": MID})]],
             size=14, name="!!tl_legend")

    s = d.new("One call at a time: the policy looks right")
    timeline(s, overlap=False)
    call(s, "One payout per approval, as the rule says.")
    notes(s, 'First payout: allowed. It uses up the approval. Second payout: blocked. When calls come one at a time, the policy works.')
    s = d.new("Overlap the calls: both payouts pass")
    timeline(s, overlap=True)
    call(s, "The fault only shows when calls overlap.")
    morph(s)
    notes(s, 'Agents run calls in parallel. If the second payout starts while the first is in flight, both go through, and the human approval loses its effect: an agentic harm.')

    # 4. research question
    s = d.new("Research question")
    box(s, 0.6, 1.45, 12.1, 1.2, CREAM)
    text(s, 0.8, 1.45, 11.7, 1.2, [[("RQ: ", {"bold": True}),
         ("When tool calls overlap, how often do validator-passing temporal policies break their English rule, "
          "and which test generator finds these faults best at an equal budget?", {})],
         [("Course topics: ", {"bold": True, "size": 15, "color": MID}),
          ("construct validity · auditing · red teaming · agentic harms · AI governance", {"size": 15, "color": MID})]],
         size=19, anchor="m", space=4)
    hyps = [("H1", "Prevalence", "A measurable share of validator-passing policies are wrong.", "✓ holds", OK_BG, OK_TX),
            ("H2", "Generators", "Concurrency-aware testing finds overlap-only faults best.", "✓ holds", OK_BG, OK_TX),
            ("H3", "Coupling", "The ranking also holds on real faults, beyond seeded ones.", "~ suggestive", "FCEFC7", "7A5B00"),
            ("H4", "LLM policies", "Same fault classes; error varies more by prompt than by sample.", "~ in part", "FCEFC7", "7A5B00")]
    for i, (hid, name, desc, verdict, bg, fg) in enumerate(hyps):
        x = 0.6 + i * 3.1
        box(s, x, 2.95, 2.85, 2.85, "FFFFFF", line="808080")
        box(s, x, 2.95, 2.85, 0.6, GRAY, line="808080")
        text(s, x, 2.95, 2.85, 0.6, f"{hid}: {name}", size=19, bold=True, align="c", anchor="m")
        text(s, x + 0.15, 3.65, 2.55, 1.5, desc, size=16)
        chip(s, x + 0.35, 5.2, 2.15, 0.42, verdict, bg, fg, size=15)
    call(s, "Concurrency-aware: steer toward orderings where order matters.")
    notes(s, 'Two questions. Do policies that pass the validator still break their rule? And which test finds the overlap bugs best? The cards show how each hypothesis turned out.')

    # 5a/5b/5c. system design, built up with morph
    def system(s, stage: int):
        W, H = 2.25, 0.95
        rule = (0.45, 2.95, 1.6, 1.0)
        pol, val, eng = (2.45, 1.55), (5.2, 1.55), (7.95, 1.55)
        rd, orc, trc = (2.45, 4.35), (7.95, 4.35), (5.2, 2.95)
        cmpb = (10.65, 2.75, 2.25, 1.4)
        box(s, *rule, CREAM, name="!!sd_rule")
        text(s, *rule, [[("English rule", {"bold": True})], "55, frozen"], size=15, align="c", anchor="m", space=0,
             name="!!sd_rule_t")
        nodes = [("pol", pol, "Policy", "reference, mutant, LLM", BLUE, 1), ("val", val, "Validator", "dogwood validate", BLUE, 1),
                 ("eng", eng, "Dogwood engine", "allow / deny", BLUE, 1), ("rd", rd, "Fixed reading", "what counts, window", ORANGE_L, 2),
                 ("orc", orc, "Oracles A + B", "Python, MonPoly", ORANGE_L, 2), ("trc", trc, "Traces", "4 generators or agents", GRAY, 3)]
        for nm, (x, y), head, sub, fill, st in nodes:
            if stage >= st:
                box(s, x, y, W, H, fill, name=f"!!sd_{nm}")
                text(s, x, y, W, H, [[(head, {"bold": True, "size": 16})], [(sub, {"size": 13})]], align="c", anchor="m",
                     space=0, name=f"!!sd_{nm}_t")
        arrow(s, rule[0] + rule[2], 3.2, pol[0], pol[1] + H / 2, name="!!sd_a1")
        arrow(s, pol[0] + W, pol[1] + H / 2, val[0], val[1] + H / 2, name="!!sd_a2")
        arrow(s, val[0] + W, val[1] + H / 2, eng[0], eng[1] + H / 2, name="!!sd_a3")
        text(s, 10.3, 1.3, 2.7, 0.4, "proxy: what is enforced", size=14, italic=True, color=BLUE_D, name="!!sd_proxy")
        text(s, 2.45, 2.6, 5.0, 0.35, "LLM policies get ≤ 3 validator repair turns", size=12, color=MID, name="!!sd_repair")
        if stage >= 2:
            arrow(s, rule[0] + rule[2], 3.7, rd[0], rd[1] + H / 2, name="!!sd_a4")
            arrow(s, rd[0] + W, rd[1] + H / 2, orc[0], orc[1] + H / 2, name="!!sd_a5")
            text(s, 10.3, 5.0, 2.7, 0.4, "target: what the rule means", size=14, italic=True, color=ORANGE_D, name="!!sd_target")
        if stage >= 3:
            box(s, *cmpb, GOLD, name="!!sd_cmp")
            text(s, *cmpb, [[("Verdicts differ?", {"bold": True, "size": 16})],
                            [("counterexample, shrunk, triaged into 5 bins", {"size": 13})]], align="c", anchor="m", space=2,
                 name="!!sd_cmp_t")
            arrow(s, trc[0] + W, trc[1] + 0.3, eng[0], eng[1] + H - 0.15, name="!!sd_a6")
            arrow(s, trc[0] + W, trc[1] + H - 0.3, orc[0], orc[1] + 0.15, name="!!sd_a7")
            arrow(s, eng[0] + W, eng[1] + H / 2, cmpb[0] + 0.5, cmpb[1], name="!!sd_a8")
            arrow(s, orc[0] + W, orc[1] + H / 2, cmpb[0] + 0.5, cmpb[1] + cmpb[3], name="!!sd_a9")
            text(s, 0.45, 5.45, 12.4, 0.45, "836 seeded mutants  ·  2,475 LLM policies  ·  oracles agree on 7,486 decisions  ·  "
                 "588 agent episodes", size=15, color=MID, align="c", name="!!sd_nums")

    s = d.new("System design: two paths from each rule")
    system(s, 3)
    call(s, "Same trace, two paths: any disagreement is a counterexample.")
    notes(s, 'Dogwood runs the policy. A checker knows the right answer. If they disagree, the policy has a bug.')

    # 6b. experiment setup
    s = d.new("Experiment setup")
    for i, (big, lab) in enumerate((("55", "English rules, from AWS and Dogwood docs and a customer-service benchmark"),
                                    ("836", "policies with one planted bug, all passing the validator"),
                                    ("2,475", "policies written by three open-weight LLMs"),
                                    ("588", "agent runs replayed against every policy"))):
        x = 0.6 + i * 3.1
        box(s, x, 1.45, 2.85, 2.3, CREAM)
        text(s, x + 0.18, 1.55, 2.5, 0.9, big, size=44, bold=True, color=ORANGE)
        text(s, x + 0.18, 2.45, 2.5, 1.3, lab, size=15)
    text(s, 0.6, 4.05, 12.1, 1.8, [
        [("LLMs: ", {"bold": True}), ("Qwen3.5-27B, Gemma 4 31B, Mistral Small 3.2; 3 prompt wordings × 5 tries per rule, "
          "up to 3 fixes after a validator error", {})],
        [("Tests: ", {"bold": True}), ("4 tests with the same budget (10 to 320 decisions); 1,000 runs on each overlap bug", {})],
        [("Correct answers: ", {"bold": True}), ("two independent checkers, agreeing on all 7,486 decisions compared; "
          "one engine, Dogwood v1.2.0", {})],
    ], size=16, bullets=True, space=8)
    call(s, "Same rules, many policies, four tests, recorded agent runs.")
    notes(s, "Here is what I tested. 55 English rules. Across them, 836 policies with a planted bug, and 2,475 written "
             "by three LLMs. Four tests try calls against each policy, with the same budget. And 588 recorded agent runs "
             "check whether overlap happens in practice.")

    # 7. LLM arm
    s = d.new("LLM-written policies: valid but wrong")
    for i, (big, lab) in enumerate((("79%", "of 2,475 LLM-written policies pass the validator (with repair)"),
                                    ("65%", "of those valid policies break their English rule"),
                                    ("22", "of 1,271 faults appear only when calls overlap"))):
        x = 0.6 + i * 4.1
        box(s, x, 1.45, 3.85, 1.75, CREAM)
        text(s, x + 0.2, 1.5, 3.45, 0.85, big, size=44, bold=True, color=ORANGE)
        text(s, x + 0.2, 2.35, 3.45, 0.85, lab, size=15)
    rows = [("Model", "Valid", "Wrong", "Overlap-only"),
            ("Qwen3.5-27B", "82%", "73%", "9"), ("Gemma 4 31B", "93%", "51%", "11"),
            ("Mistral Small 3.2", "60%", "78%", "2"), ("All", "79%", "65%", "22")]
    tbl = s.shapes.add_table(5, 4, Inches(0.6), Inches(3.5), Inches(6.9), Inches(2.3)).table
    for c, wdt in enumerate((2.7, 1.2, 1.2, 1.8)):
        tbl.columns[c].width = Inches(wdt)
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            cell_style(tbl.cell(r, c), v, bold=(r in (0, 4)), fill=GRAY if r == 0 else "FFFFFF", align="l" if c == 0 else "r")
    text(s, 7.85, 3.45, 4.9, 2.4, [
        [("Most faults are ", {}), ("sequential", {"bold": True}), (": 687 false blocks, 562 unsafe allows", {})],
        [("The ", {}), ("rule", {"bold": True}), (" explains 24.5% of the variation; the prompt template 0.1%", {})],
        [("Gemma varies by prompt (84%); Qwen and Mistral vary within a prompt", {})],
    ], size=16, bullets=True, space=10)
    call(s, "Two in three valid LLM policies are wrong.")
    notes(s, 'Three open-weight LLMs wrote 2,475 policies. 79 percent pass the validator, and 65 percent of those break their rule. Only 22 fail just when calls overlap. The rule explains far more of the error than the prompt wording.')

    # 8. generators (native charts)
    s = d.new("Which test finds overlap bugs?")
    cats = ["10", "20", "40", "80", "160", "320"]
    for i, (data, ttl) in enumerate(((h2, "13 seeded overlap-only mutants (H2)"), (h3, "20 LLM-written overlap-only faults (H3)"))):
        cd = CategoryChartData()
        cd.categories = cats
        for g in ["AWARE", "CONC", "EXH", "SEQ"]:
            cd.add_series(g, data[g])
        x = 0.45 + i * 4.45
        gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(x), Inches(1.35), Inches(4.35), Inches(4.55), cd)
        ch = gf.chart
        ch.font.name, ch.font.size = FONT, Pt(12)
        ch.has_title = True
        ch.chart_title.text_frame.text = ttl
        tp = ch.chart_title.text_frame.paragraphs[0]
        tp.runs[0].font.size, tp.runs[0].font.bold, tp.runs[0].font.name = Pt(14), True, FONT
        ch.has_legend = True
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(12)
        va = ch.value_axis
        va.maximum_scale, va.minimum_scale, va.major_unit = 0.7, 0.0, 0.1
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = rgb("DDDDDD")
        va.format.line.fill.background()
        va.tick_labels.font.size = Pt(11)
        va.has_title = True
        va.axis_title.text_frame.text = "share of seeds that find it"
        va.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(11)
        va.axis_title.text_frame.paragraphs[0].runs[0].font.bold = False
        va.axis_title.text_frame.paragraphs[0].runs[0].font.name = FONT
        ca = ch.category_axis
        ca.tick_labels.font.size = Pt(11)
        ca.has_title = True
        ca.axis_title.text_frame.text = "budget (policy decisions)"
        ca.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(11)
        ca.axis_title.text_frame.paragraphs[0].runs[0].font.bold = False
        ca.axis_title.text_frame.paragraphs[0].runs[0].font.name = FONT
        markers = {"AWARE": XL_MARKER_STYLE.CIRCLE, "CONC": XL_MARKER_STYLE.SQUARE,
                   "EXH": XL_MARKER_STYLE.TRIANGLE, "SEQ": XL_MARKER_STYLE.DIAMOND}
        for ser in ch.plots[0].series:
            col = GEN_COL[ser.name]
            ser.smooth = False
            ser.format.line.color.rgb = rgb(col)
            ser.format.line.width = Pt(2.75 if ser.name == "AWARE" else 2.0)
            ser.marker.style = markers[ser.name]
            ser.marker.size = 7
            ser.marker.format.fill.solid()
            ser.marker.format.fill.fore_color.rgb = rgb(col)
            ser.marker.format.line.color.rgb = rgb("FFFFFF")
    text(s, 9.4, 1.4, 3.6, 4.6, [
        [("The four tests", {"bold": True, "size": 17})],
        [("AWARE", {"bold": True, "color": GEN_COL["AWARE"]}), (": overlaps calls on purpose, on the same approval", {})],
        [("CONC", {"bold": True, "color": GEN_COL["CONC"]}), (": overlaps calls at random", {})],
        [("EXH", {"bold": True, "color": GEN_COL["EXH"]}), (": tries every order of a few calls", {})],
        [("SEQ", {"bold": True, "color": GEN_COL["SEQ"]}), (": one call at a time", {})],
        [("Same budget for each. At 320 decisions: ", {"size": 14}), ("AWARE 0.34", {"bold": True, "color": ORANGE_D, "size": 14}),
         (", CONC 0.18, EXH 0.02, SEQ 0.01", {"size": 14})],
        [("LLM bugs: only 2 distinct", {"size": 14, "color": MID})],
    ], size=15, space=7)
    call(s, "Overlapping calls on purpose finds these bugs about twice as often.")
    notes(s, 'Four tests, same budget. SEQ sends one call at a time. CONC overlaps calls at random. EXH tries every order of a few calls. AWARE overlaps calls on purpose: it sends a second call on the same approval while the first is still running. AWARE found a planted bug in 34% of runs, about twice as often as random overlap at 18%. Tests that send one call at a time found almost none. The LLM-written bugs show the same order, but they are only two distinct mistakes, so that result is weaker.')

    # 8b. demo video (demo/record_video.py records demo/demo.py)
    s = d.new("Demo: valid, then wrong under overlap")
    vw, vh = 8.2, 8.2 * 9 / 16
    s.shapes.add_movie(str(ROOT / "demo/demo.mp4"), Inches((13.333 - vw) / 2), Inches(1.3), Inches(vw), Inches(vh),
                       poster_frame_image=str(ROOT / "demo/demo-poster.png"), mime_type="video/mp4")
    call(s, "Right one call at a time; wrong when calls overlap.")
    notes(s, "Here is one of those LLM policies. It passes the validator. One call at a time, every verdict is right. "
             "Send the second deletion while the first is in flight, and the policy allows it. AWARE finds this fault "
             "in every run; sequential tests never do.")

    # 9. real agents
    s = d.new("Agents overlap their calls often")
    for i, (big, lab) in enumerate((("49%", "of episodes had two governed calls in flight, with no hint"),
                                    ("68%", "with a hint that the agent may work in parallel"),
                                    ("71%", "contain a call some faulty LLM policy wrongly allows"),
                                    ("124", "episodes have a wrong allow that needs overlap"))):
        x = 0.6 + i * 3.1
        box(s, x, 1.5, 2.85, 2.3, CREAM)
        text(s, x + 0.18, 1.6, 2.5, 0.9, big, size=44, bold=True, color=ORANGE)
        text(s, x + 0.18, 2.5, 2.5, 1.5, lab, size=16)
    text(s, 0.6, 4.15, 12.1, 1.6, [
        [("Qwen and Gemma as tool-calling agents: 49 scenarios, 588 episodes, simulated tools. "
          "Reference policies made no mistakes.", {})],
        [("The overlap-only R27 fault fired once, in a hinted Gemma episode (12 policies).", {})],
    ], size=17, bullets=True, space=8)
    call(s, "Agents create the overlap that triggers these faults.")
    notes(s, 'Do agents actually do this? Yes. In half the runs, an agent had two calls going at the same time. With a hint to work in parallel, two thirds. And once, an overlap bug really let a payout through.')

    # 10. discussion
    s = d.new("What it supports, and its limits")
    cols = (("What the evidence supports", [
                "False assurance: 65% of validator-passing LLM policies break their rule",
                "Overlap-only faults are few (22 of 1,271), and one-at-a-time tests miss them",
                "AI governance gap: whoever deploys a policy must check its meaning"], "FFFFFF"),
            ("Limitations", [
                "Overlap modeled by event order; engine races untested",
                "“Overlap-only” is bounded by the search",
                "H3 rests on 2 distinct behaviours",
                "One engine (Dogwood v1.2.0); simulated tools"], "FFFFFF"))
    for i, (head, items, fill) in enumerate(cols):
        x = 0.6 + i * 6.2
        box(s, x, 1.45, 5.9, 4.35, fill, line="808080")
        box(s, x, 1.45, 5.9, 0.7, GRAY if i else CREAM, line="808080")
        text(s, x, 1.45, 5.9, 0.7, head, size=21, bold=True, align="c", anchor="m")
        text(s, x + 0.25, 2.35, 5.4, 3.35, items, size=20, bullets=True, space=12)
    call(s, "Test each policy against its rule, with overlapping calls.")
    notes(s, 'The main finding is false assurance: a validator pass looks like a safety check, yet two in three passing LLM policies break their rule. That is a governance gap, and the check of meaning belongs to whoever deploys the policy. Overlap-only faults are few, but agents create the overlap and ordinary tests miss them. Limits: modeled overlap, a bounded search, two distinct H3 cases, one engine. Thank you.')

    # 11. thank you (template slide) + repo link
    text(d.thanks, 2.0, 4.3, 9.33, 0.6, "github.com/oankit/valid-but-wrong-under-concurrency", size=20, align="c", color=MID)
    notes(d.thanks, 'Code, data and the demo are in the repository.')
    d.finish()


if __name__ == "__main__":
    build(Path(sys.argv[1]))
    print("wrote", OUT)
