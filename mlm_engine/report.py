"""APA 7 publication-style report (Word) and Excel export."""
from __future__ import annotations

import datetime as dt
import io
import re

import numpy as np
import pandas as pd
import scipy
import statsmodels
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from . import figures as F
from .core import fmt_p, nolead, num, plural

APP = "IIM Kozhikode MLM Engine"
DEV = "Prof. Sreejesh S."
from . import __version__ as VERSION

# Every reference the report can cite. In-text keys are matched literally; only cited works are listed.
REFS = {
    "Aguinis et al., 2013": "Aguinis, H., Gottfredson, R. K., & Culpepper, S. A. (2013). Best-practice recommendations for estimating cross-level interaction effects using multilevel modeling. *Journal of Management, 39*(6), 1490–1528. https://doi.org/10.1177/0149206313478188",
    "Belsley et al., 1980": "Belsley, D. A., Kuh, E., & Welsch, R. E. (1980). *Regression diagnostics: Identifying influential data and sources of collinearity*. Wiley.",
    "Bliese, 2000": "Bliese, P. D. (2000). Within-group agreement, non-independence, and reliability: Implications for data aggregation and analysis. In K. J. Klein & S. W. J. Kozlowski (Eds.), *Multilevel theory, research, and methods in organizations: Foundations, extensions, and new directions* (pp. 349–381). Jossey-Bass.",
    "Brown & Forsythe, 1974": "Brown, M. B., & Forsythe, A. B. (1974). Robust tests for the equality of variances. *Journal of the American Statistical Association, 69*(346), 364–367. https://doi.org/10.1080/01621459.1974.10482955",
    "Burke & Dunlap, 2002": "Burke, M. J., & Dunlap, W. P. (2002). Estimating interrater agreement with the average deviation index: A user’s guide. *Organizational Research Methods, 5*(2), 159–172. https://doi.org/10.1177/1094428102005002002",
    "Burke et al., 1999": "Burke, M. J., Finkelstein, L. M., & Dusig, M. S. (1999). On average deviation indices for estimating interrater agreement. *Organizational Research Methods, 2*(1), 49–68. https://doi.org/10.1177/109442819921004",
    "Chan, 1998": "Chan, D. (1998). Functional relations among constructs in the same content domain at different levels of analysis: A typology of composition models. *Journal of Applied Psychology, 83*(2), 234–246. https://doi.org/10.1037/0021-9010.83.2.234",
    "Cronbach, 1951": "Cronbach, L. J. (1951). Coefficient alpha and the internal structure of tests. *Psychometrika, 16*(3), 297–334. https://doi.org/10.1007/BF02310555",
    "Enders & Tofighi, 2007": "Enders, C. K., & Tofighi, D. (2007). Centering predictor variables in cross-sectional multilevel models: A new look at an old issue. *Psychological Methods, 12*(2), 121–138. https://doi.org/10.1037/1082-989X.12.2.121",
    "Hofmann, 1997": "Hofmann, D. A. (1997). An overview of the logic and rationale of hierarchical linear models. *Journal of Management, 23*(6), 723–744. https://doi.org/10.1177/014920639702300602",
    "James et al., 1984": "James, L. R., Demaree, R. G., & Wolf, G. (1984). Estimating within-group interrater reliability with and without response bias. *Journal of Applied Psychology, 69*(1), 85–98. https://doi.org/10.1037/0021-9010.69.1.85",
    "Johnson, 2014": "Johnson, P. C. D. (2014). Extension of Nakagawa & Schielzeth’s R²GLMM to random slopes models. *Methods in Ecology and Evolution, 5*(9), 944–946. https://doi.org/10.1111/2041-210X.12225",
    "Johnson & Neyman, 1936": "Johnson, P. O., & Neyman, J. (1936). Tests of certain linear hypotheses and their application to some educational problems. *Statistical Research Memoirs, 1*, 57–93.",
    "LaHuis & Ferguson, 2009": "LaHuis, D. M., & Ferguson, M. W. (2009). The accuracy of significance tests for slope variance components in multilevel random coefficient models. *Organizational Research Methods, 12*(3), 418–435. https://doi.org/10.1177/1094428107308984",
    "Lai & Kwok, 2015": "Lai, M. H. C., & Kwok, O. (2015). Examination of the rules of thumb of not using multilevel modeling: The “design effect smaller than two” rule. *The Journal of Experimental Education, 83*(3), 423–438. https://doi.org/10.1080/00220973.2014.907229",
    "LeBreton & Senter, 2008": "LeBreton, J. M., & Senter, J. L. (2008). Answers to 20 questions about interrater reliability and interrater agreement. *Organizational Research Methods, 11*(4), 815–852. https://doi.org/10.1177/1094428106296642",
    "Maas & Hox, 2005": "Maas, C. J. M., & Hox, J. J. (2005). Sufficient sample sizes for multilevel modeling. *Methodology, 1*(3), 86–92. https://doi.org/10.1027/1614-2241.1.3.86",
    "Nakagawa & Schielzeth, 2013": "Nakagawa, S., & Schielzeth, H. (2013). A general and simple method for obtaining R² from generalized linear mixed-effects models. *Methods in Ecology and Evolution, 4*(2), 133–142. https://doi.org/10.1111/j.2041-210x.2012.00261.x",
    "Preacher et al., 2006": "Preacher, K. J., Curran, P. J., & Bauer, D. J. (2006). Computational tools for probing interactions in multiple linear regression, multilevel modeling, and latent curve analysis. *Journal of Educational and Behavioral Statistics, 31*(4), 437–448. https://doi.org/10.3102/10769986031004437",
    "Raudenbush & Bryk, 2002": "Raudenbush, S. W., & Bryk, A. S. (2002). *Hierarchical linear models: Applications and data analysis methods* (2nd ed.). Sage.",
    "Seabold & Perktold, 2010": "Seabold, S., & Perktold, J. (2010). Statsmodels: Econometric and statistical modeling with Python. In S. van der Walt & J. Millman (Eds.), *Proceedings of the 9th Python in Science Conference* (pp. 92–96). https://doi.org/10.25080/Majora-92bf1922-011",
    "Shapiro & Wilk, 1965": "Shapiro, S. S., & Wilk, M. B. (1965). An analysis of variance test for normality (complete samples). *Biometrika, 52*(3–4), 591–611. https://doi.org/10.1093/biomet/52.3-4.591",
    "Snijders & Bosker, 2012": "Snijders, T. A. B., & Bosker, R. J. (2012). *Multilevel analysis: An introduction to basic and advanced multilevel modeling* (2nd ed.). Sage.",
    "Stram & Lee, 1994": "Stram, D. O., & Lee, J. W. (1994). Variance components testing in the longitudinal mixed effects model. *Biometrics, 50*(4), 1171–1177. https://doi.org/10.2307/2533455",
}
# --------------------------------------------------------------------------- docx helpers
def _set_cell_border(cell, **kw):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcPr.append(borders)
    for edge in ("top", "bottom", "left", "right"):
        val = kw.get(edge)
        el = borders.find(qn(f"w:{edge}"))
        if el is None:
            el = OxmlElement(f"w:{edge}")
            borders.append(el)
        if val:
            el.set(qn("w:val"), "single"); el.set(qn("w:sz"), str(val)); el.set(qn("w:color"), "000000"); el.set(qn("w:space"), "0")
        else:
            el.set(qn("w:val"), "nil")


def add_runs(par, text, size=None, italic=False, bold=False, font=None):
    """Mini-markup: **bold**, *italic*, _{sub}, ^{sup}; \\* is a literal asterisk."""
    text = text.replace("\\*", "\x00")
    for seg in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
        if not seg:
            continue
        b = seg.startswith("**") and seg.endswith("**")
        it = (not b) and seg.startswith("*") and seg.endswith("*") and len(seg) > 1
        body = seg[2:-2] if b else seg[1:-1] if it else seg
        for p in re.split(r"(_\{[^}]*\}|\^\{[^}]*\})", body):
            if not p:
                continue
            sub = p.startswith("_{"); sup = p.startswith("^{")
            r = par.add_run((p[2:-1] if (sub or sup) else p).replace("\x00", "*"))
            r.bold = bold or b
            r.italic = italic or it
            r.font.subscript = sub
            r.font.superscript = sup
            if size:
                r.font.size = Pt(size)
            if font:
                r.font.name = font
    return par


class Report:
    """Journal-style report. Content and order live in build(); output primitives are overridden by PdfReport."""

    LINE = 2.0     # body line spacing (APA manuscript: double)

    def __init__(self, eng, title=None, author=None, affiliation=None):
        self.e, self.R, self.cfg = eng, eng.R, eng.cfg
        self.tn, self.fn, self.prefix = 0, 0, ""
        self.cited = set()
        self.title = title or f"Multilevel Analysis of {self.cfg.outcome_label or self.cfg.outcome}"
        self.author = author or ""
        self.aff = affiliation or ""
        self._init_backend()

    # ======================================================================== backend: Word
    def _init_backend(self):
        self.doc = Document()
        self._styles()

    def _styles(self):
        st = self.doc.styles["Normal"]
        st.font.name = "Times New Roman"
        st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        st.font.size = Pt(12)
        pf = st.paragraph_format
        pf.line_spacing = 2.0
        pf.space_after = Pt(0)
        sec = self.doc.sections[0]
        sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(1)
        for lvl, (sz, center, ital) in {1: (12, True, False), 2: (12, False, False), 3: (12, False, True)}.items():
            h = self.doc.styles[f"Heading {lvl}"]
            h.font.name = "Times New Roman"; h.font.size = Pt(sz); h.font.bold = True; h.font.italic = ital
            h.font.color.rgb = RGBColor(0, 0, 0)
            rf = h.element.rPr.rFonts
            for att in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                if rf.get(qn(att)) is not None:
                    del rf.attrib[qn(att)]
            for att in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
                rf.set(qn(att), "Times New Roman")
            h.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
            h.paragraph_format.space_before = Pt(12); h.paragraph_format.space_after = Pt(0); h.paragraph_format.line_spacing = 2.0
            h.paragraph_format.keep_with_next = True
        hdr = sec.header.paragraphs[0]
        hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = hdr.add_run()
        for t, v in (("begin", None), ("instr", " PAGE "), ("end", None)):
            if t == "instr":
                el = OxmlElement("w:instrText"); el.set(qn("xml:space"), "preserve"); el.text = v
            else:
                el = OxmlElement("w:fldChar"); el.set(qn("w:fldCharType"), t)
            r._r.append(el)

    def title_page(self):
        doc = self.doc
        for _ in range(3):
            doc.add_paragraph()
        tp = doc.add_paragraph(); tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_runs(tp, f"**{self.title}**")
        doc.add_paragraph()
        for ln in [self.author, self.aff]:
            if ln:
                q = doc.add_paragraph(); q.alignment = WD_ALIGN_PARAGRAPH.CENTER; add_runs(q, ln)
        for ln in [f"Analysis report generated by the {APP} (version {VERSION}), developed by {DEV}", dt.date.today().strftime("%B %d, %Y").replace(" 0", " ")]:
            q = doc.add_paragraph(); q.alignment = WD_ALIGN_PARAGRAPH.CENTER; add_runs(q, ln)
        self.page_break()

    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def h(self, text, level=1):
        return self.doc.add_heading(text, level=level)

    def _par(self, text, indent=True, size=None, italic=False, hanging=False, center=False, spacing=None):
        par = self.doc.add_paragraph()
        if hanging:
            par.paragraph_format.left_indent = Inches(0.5)
            par.paragraph_format.first_line_indent = Inches(-0.5)
        elif indent:
            par.paragraph_format.first_line_indent = Inches(0.5)
        if center:
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if spacing:
            par.paragraph_format.line_spacing = spacing
        add_runs(par, text, size=size, italic=italic)
        return par

    def eqs(self, key):
        E = self.R["equations"][key]
        for ln in E["doc"] + [E["fitted_doc"]]:
            par = self.doc.add_paragraph()
            par.paragraph_format.line_spacing = 1.15
            par.paragraph_format.left_indent = Inches(0.5)
            par.paragraph_format.space_after = Pt(2)
            add_runs(par, ln, size=10.5, font="Cambria Math")
        self.doc.add_paragraph().paragraph_format.line_spacing = 1.0

    def _table(self, label, title, df, note, widths, sections, font):
        cap = self.doc.add_paragraph(); cap.paragraph_format.line_spacing = 2.0; cap.paragraph_format.keep_with_next = True
        add_runs(cap, f"**{label}**")
        t2 = self.doc.add_paragraph(); t2.paragraph_format.line_spacing = 2.0; t2.paragraph_format.keep_with_next = True
        add_runs(t2, f"*{title}*")
        nr, nc = df.shape[0] + 1, df.shape[1]
        tb = self.doc.add_table(rows=nr, cols=nc)
        tb.alignment = WD_TABLE_ALIGNMENT.CENTER
        for j, col in enumerate(df.columns):
            c = tb.cell(0, j)
            c.paragraphs[0].paragraph_format.line_spacing = 1.0
            add_runs(c.paragraphs[0], str(col), size=font)
            c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
        for i, (_, row) in enumerate(df.iterrows(), start=1):
            for j, v in enumerate(row.values):
                c = tb.cell(i, j)
                c.paragraphs[0].paragraph_format.line_spacing = 1.0
                txt = "" if (v is None or (isinstance(v, float) and np.isnan(v))) else str(v)
                add_runs(c.paragraphs[0], txt, size=font)
                c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
        for i in range(nr):
            for j in range(nc):
                _set_cell_border(tb.cell(i, j), top=8 if i == 0 else None, bottom=8 if (i == 0 or i == nr - 1) else None)
        tb.autofit = False
        for j, w in enumerate(widths):
            tb.columns[j].width = Inches(w)
            for i in range(nr):
                tb.cell(i, j).width = Inches(w)
        if note:
            par = self.doc.add_paragraph(); par.paragraph_format.line_spacing = 1.0; par.paragraph_format.space_before = Pt(4)
            add_runs(par, "*Note.* " + note, size=10)
        self.doc.add_paragraph().paragraph_format.line_spacing = 1.0

    def _figure(self, label, title, png, note, width):
        cap = self.doc.add_paragraph(); cap.paragraph_format.keep_with_next = True
        add_runs(cap, f"**{label}**")
        t2 = self.doc.add_paragraph(); t2.paragraph_format.keep_with_next = True
        add_runs(t2, f"*{title}*")
        par = self.doc.add_paragraph(); par.alignment = WD_ALIGN_PARAGRAPH.CENTER; par.paragraph_format.line_spacing = 1.0
        par.paragraph_format.keep_with_next = bool(note)
        par.add_run().add_picture(io.BytesIO(png), width=Inches(width))
        if note:
            n = self.doc.add_paragraph(); n.paragraph_format.line_spacing = 1.0
            add_runs(n, "*Note.* " + note, size=10)
        self.doc.add_paragraph().paragraph_format.line_spacing = 1.0

    def finish(self) -> bytes:
        buf = io.BytesIO()
        self.doc.save(buf)
        return buf.getvalue()

    # ======================================================================== shared logic
    def cite_scan(self, text):
        for k in REFS:
            names, year = k.rsplit(", ", 1)
            forms = [k, f"{names} ({year})", f"{names.replace(' & ', ' and ')} ({year})"]
            if any(f in text for f in forms):
                self.cited.add(k)

    @staticmethod
    def apa_italics(text):
        """Italicise statistical symbols (b, SE, z, p, F, W, N, J, M, SD, k, df, r) outside bold/italic segments (APA 7)."""
        text = text.replace("\\*", "\x00")
        out = []
        for seg in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
            if seg.startswith("*"):
                out.append(seg)
            else:
                out.append(re.sub(r"(?<![\w*])(b|SE|z|p|F|W|N|J|M|SD|k|df|r)(?=\s?[=<>(≥≤])", r"*\1*", seg))
        return "".join(out).replace("\x00", "\\*")

    def p(self, text, indent=True, **kw):
        self.cite_scan(text)
        return self._par(self.apa_italics(text), indent=indent, **kw)

    def table(self, title, df, note=None, widths=None, sections=(), font=10, **_):
        self.tn += 1
        if note:
            self.cite_scan(note)
        if not widths:
            nc = df.shape[1]
            first = min(2.6, max(1.6, 0.11 * max(len(str(x)) for x in [df.columns[0]] + list(df.iloc[:, 0].astype(str)))))
            first = min(first, 6.5 - 0.55 * (nc - 1)) if nc > 1 else 6.5
            widths = [first] + [(6.5 - first) / (nc - 1)] * (nc - 1) if nc > 1 else [6.5]
        self._table(f"Table {self.prefix}{self.tn}", title, df, note, widths, sections, font)

    def tbl(self, spec):
        if spec:
            self.table(spec["title"], spec["df"], note=spec.get("note"), widths=spec.get("widths"), sections=spec.get("sections", ()), font=spec.get("font", 10))

    def figure(self, title, fig, note=None, width=6.3):
        if fig is None:
            return
        self.fn += 1
        if note:
            self.cite_scan(note)
        self._figure(f"Figure {self.prefix}{self.fn}", title, F.to_png(fig), note, width)

    def references(self):
        self.h("References", 1)
        for k in sorted(self.cited, key=lambda s_: REFS[s_]):
            self._par(REFS[k], indent=False, hanging=True)

    # ======================================================================== content
    def build(self) -> bytes:
        from . import journal as Jn
        R, e, cfg = self.R, self.e, self.cfg
        Y = cfg.outcome_label or cfg.outcome
        G = (cfg.group_label or "group").lower()
        M = R["models"]
        H = R.get("hypotheses") or []
        nb = Jn.numbering(e)
        tm = f"Table {nb['models']}"
        fig_of = lambda pr: f"Figure {R['probing'].index(pr) + 1}"  # noqa: E731

        self.title_page()

        if H:
            self.h("Hypotheses", 1)
            for h in H:
                self.p(f"**Hypothesis {h['id'].replace('H', '')}.** {(h['text'] or Jn.auto_statement(e, h)).rstrip('.')}.", indent=False)

        # ---------------------------------------------------------------- Method
        self.h("Method", 1)
        self.h("Sample and Data Structure", 2)
        for t in Jn.method_sample(e):
            self.p(t)
        self.h("Measures", 2)
        for t in Jn.method_measures(e):
            self.p(t)
        self.h("Analytic Strategy", 2)
        for t in Jn.method_strategy(e):
            self.p(t)

        # ---------------------------------------------------------------- Results
        self.h("Results", 1)
        self.h("Preliminary Analyses", 2)
        for t in Jn.results_prelim(e):
            self.p(t)
        self.tbl(Jn.table_desc_corr(e))
        self.tbl(Jn.table_aggregation(e))

        self.h("Hypothesis Tests" if H else "Multilevel Model Results", 2)
        self.p(f"{tm} presents the model-building sequence, from the null model (Model 0) to the final model (Model {list(M)[-1][1:]}).")
        self.tbl(Jn.table_models(e))
        if H:
            for h in H:
                self.h(f"Hypothesis {h['id'].replace('H', '')}", 3)
                self.p(Jn.hypothesis_paragraph(e, h, tm, fig_of))
        else:
            for t in Jn.results_models(e, tm):
                self.p(t)
        for spec in Jn.table_simple_slopes(e):
            self.tbl(spec)
        for pr in R["probing"]:
            if pr.get("cat"):
                note = (f"Left: predicted {Y} across {pr['x_label']} in each category of {pr['w_label']}. Right: simple slope of {pr['x_label']} in each category "
                        f"with its {int(round((1 - cfg.alpha) * 100))}% confidence interval.")
            else:
                note = (f"Left: predicted {Y} at low (−1 *SD*), mean and high (+1 *SD*) {pr['w_label']}. Right: slope of {pr['x_label']} across the observed range of "
                        f"{pr['w_label']} with its 95% confidence band; dashed lines mark Johnson–Neyman boundaries (Johnson & Neyman, 1936).")
            self.figure(f"Cross-Level Interaction Between {pr['x_label']} and {pr['w_label']} in Predicting {Y}", F.fig_cross(e, R, pr), note=note)
        if H:
            self.tbl(Jn.hypothesis_table(e))

        self.h("Variance Explained and Model Fit", 2)
        for t in Jn.results_variance(e):
            self.p(t)

        self.h("Robustness and Assumption Checks", 2)
        for t in Jn.results_robust(e):
            self.p(t.replace("{TA}", str(nb["assump"])))
        self.tbl(Jn.table_assumptions(e))

        self.h("Summary of Findings", 2)
        if H:
            sup = [h for h in H if h.get("supported")]
            self.p(f"Of the {len(H)} hypotheses, {len(sup)} {'was' if len(sup) == 1 else 'were'} supported"
                   + (f" ({', '.join(h['id'] for h in sup)})" if sup else "") + ". "
                   + " ".join(f"{h['id']} ({(h['text'] or Jn.auto_statement(e, h)).rstrip('.')}): {h['verdict'].lower()}." for h in H))
        for t in self.summary():
            self.p(t)

        self.page_break()
        self.references()

        # ---------------------------------------------------------------- Appendix A: step-by-step (supplement)
        self.page_break()
        self.prefix, self.tn, self.fn = "A", 0, 0
        self.h("Appendix A: Step-by-Step Model Details", 1)
        self.p("This appendix documents every step of the model-building sequence: the estimates of each model, its equations, a plain-language interpretation of "
               "every coefficient and supporting figures. It is intended as online supplementary material.", indent=True)
        self.supplement()

        # ---------------------------------------------------------------- Appendix B: settings
        self.page_break()
        self.h("Appendix B: Analysis Settings and Reproducibility", 1)
        st = [f"Software: {APP} {VERSION}; Python statsmodels {statsmodels.__version__}; SciPy {scipy.__version__}; pandas {pd.__version__}.",
              f"Estimation: REML for reported estimates; ML for deviance comparisons of fixed effects. Random-effects covariance: {cfg.re_cov}.",
              f"Significance level α = {cfg.alpha}; hypothesis tests: {'one-tailed for directional hypotheses' if cfg.hyp_tails == 'one' else 'two-tailed'}, "
              f"{'in the model in which each effect was introduced' if cfg.hyp_model == 'entry' else 'in the final model'}.",
              f"Bootstrap resamples = {cfg.bootstrap:,} (seed {cfg.seed}); minimum group size = {cfg.min_group_size}.",
              f"Outcome: {Y} ({cfg.outcome}). Grouping variable: {cfg.group}."]
        for m_ in M.values():
            st.append(f"{m_['label']}: optimiser {m_['optimizer']}, converged = {m_['converged']}.")
        for s_ in st:
            self.p(s_, indent=False)
        return self.finish()

    def supplement(self):
        R, e, cfg = self.R, self.e, self.cfg
        G = (cfg.group_label or "group").lower()
        T, M = R["text"], R["models"]
        self.h("Step 1: Null Model", 2)
        self.step_table("M0", "Estimates of the Null Model (Model 0)")
        for t in T["M0"]:
            self.p(t)
        self.p(T["M0_decision"])
        self.eqs("M0")
        self.figure("Partition of Outcome Variance in the Null Model", F.fig_variance(R))
        self.figure(f"Empirical-Bayes Estimates of {G.capitalize()} Means With 95% Intervals", F.fig_caterpillar(R),
                    note=f"Dashed line = grand mean (γ_{{00}} = {num(R['null']['g00'])}). Estimates are shrunken toward the grand mean in proportion to their unreliability.")
        if "M1" in M:
            self.h("Step 2: Level-1 Predictors", 2)
            self.step_table("M1", "Estimates of Model 1 (Level-1 Predictors)")
            self.eqs("M1")
            for t in T["M1"]:
                self.p(t)
        if "M2" in M:
            self.h("Step 3: Level-2 Predictors", 2)
            if R["aggregation"]:
                for t in T["aggregation"]:
                    self.p(t)
                for a in R["aggregation"]:
                    if "rwg_table" in a:
                        self.figure(f"Distribution of Within-Group Agreement for {a['label']}", F.fig_rwg(a), width=4.8,
                                    note="Dashed line = conventional .70 criterion; solid line = median.")
            self.step_table("M2", "Estimates of Model 2 (Level-2 Predictors)")
            self.eqs("M2")
            for t in T["M2_all"] if "M2_all" in T else T["M2"]:
                self.p(t)
        if "M3" in M:
            self.h("Step 4: Random Slopes", 2)
            self.step_table("M3", "Estimates of Model 3 (Random Slopes)")
            self.eqs("M3")
            for t in T["M3"]:
                self.p(t)
            for st in e.slope_terms:
                self.figure(f"Group-Specific Slopes of {F.short(e.lab[st])}", F.fig_random_slopes(e, R, st),
                            note="Thin lines are empirical-Bayes estimates of each group’s slope; the dashed line is the average slope.")
        if "M4" in M:
            self.h("Step 5: Cross-Level Interactions", 2)
            self.step_table("M4", "Estimates of Model 4 (Cross-Level Interactions)")
            self.eqs("M4")
            for t in T["M4"]:
                self.p(t)
        self.h("Model Comparison", 2)
        for t in T["comparison"]:
            self.p(t)
        self.comparison_table()
        last = list(M.keys())[-1]
        self.figure(f"Fixed Effects of the Final Model (Model {last[1:]})", F.fig_coef(e, R, last), note="Points are REML estimates; bars are confidence intervals.")
        self.h("Assumption Checks", 2)
        for t in T["assumptions"]:
            self.p(t)
        self.figure(f"Residual Diagnostics for Model {last[1:]}", F.fig_diagnostics(e, R),
                    note="Q-Q plots of empirical-Bayes random effects are approximate because the estimates are shrunken.")
        lf = F.fig_linearity(e, R)
        if lf is not None:
            self.figure("Level-1 Residuals Against Each Continuous Level-1 Predictor", lf, note="Solid line = LOWESS smoother; a flat line supports linearity.")

    # ---------------- appendix tables
    def step_table(self, key, title):
        e, R = self.e, self.R
        m = R["models"][key]
        rows = [["*Fixed effects*", "", "", "", "", ""]]
        for r in m["table"].itertuples():
            rows.append(["Intercept (γ_{00})" if r.term == "Intercept" else F.short(r.label), num(r.b), num(r.se), num(r.z), fmt_p(r.p).replace("= ", ""), f"[{num(r.lo)}, {num(r.hi)}]"])
        vc = m["vc"]
        rows.append(["*Random effects (variance)*", "", "", "", "", ""])
        rows.append(["σ^{2} (Level-1 residual)", num(vc["sigma2"]), "", "", "", ""])
        for k_, v in vc["tau"].items():
            rows.append(["τ_{00} (intercept)" if k_ == "Intercept" else f"τ_{{11}} (slope of {F.short(e.lab.get(k_, k_))})", num(v), "", "", "", ""])
        for (a, b), v in vc["corr"].items():
            rows.append([f"Intercept–slope correlation ({F.short(e.lab.get(b, b))})", nolead(v), "", "", "", ""])
        rows.append(["Deviance (ML)", num(-2 * R["ml"][key]["llf"]), "", "", "", ""])
        self.table(title, pd.DataFrame(rows, columns=["Parameter", "Estimate", "*SE*", "*z*", "*p*", "95% CI"]), widths=[2.65, 0.8, 0.6, 0.65, 0.6, 1.2],
                   note="Fixed effects are REML estimates with Wald *z* tests; categorical predictors are dummy-coded against the reference category named in each row.")

    def comparison_table(self):
        C = self.R["comparison"]
        rows = []
        for _, r in C.iterrows():
            rows.append([f"Model {r.model[1:]}: {r.label}", int(r.k), num(r.deviance, 1), num(r.AIC, 1), num(r.BIC, 1),
                         ("" if pd.isna(r.get("vs")) else f"vs Model {r.vs[1:]}"), "" if pd.isna(r.get("chi2")) else num(r.chi2),
                         "" if pd.isna(r.get("df")) else int(r.df), "" if pd.isna(r.get("p")) else fmt_p(r.p).replace("= ", "")])
        self.table("Comparison of Nested Models", pd.DataFrame(rows, columns=["Model", "*k*", "Deviance", "AIC", "BIC", "Test", "χ^{2}", "*df*", "*p*"]),
                   widths=[1.9, 0.35, 0.7, 0.65, 0.65, 0.85, 0.55, 0.35, 0.5],
                   note="*k* = number of estimated parameters. Fixed-effect comparisons use ML deviance differences. The random-slope test compares REML fits with identical fixed effects "
                        "against a 50:50 mixture of χ^{2} distributions (Stram & Lee, 1994).", font=9)

    def summary(self):
        R, e, cfg = self.R, self.e, self.cfg
        Y = cfg.outcome_label or cfg.outcome
        G = (cfg.group_label or "group").lower()
        out = [f"{num(100 * R['null']['icc'], 1)}% of the variance in {Y} lay between {plural(G)} (ICC = {nolead(R['null']['icc'], 3)}), "
               + ("justifying a multilevel analysis." if R["null"]["LR_p"] < cfg.alpha else "although this variance was not statistically significant.")]
        last = list(R["models"].keys())[-1]
        tb = R["models"][last]["table"]
        sig = tb[(tb.term != "Intercept") & (tb.p < cfg.alpha)]
        ns = tb[(tb.term != "Intercept") & (tb.p >= cfg.alpha)]
        if len(sig):
            out.append(f"In the final model (Model {last[1:]}), the following effects were statistically significant: "
                       + "; ".join(f"{F.short(r.label)} (*b* = {num(r.b)}, *p* {fmt_p(r.p)})" for _, r in sig.iterrows()) + ".")
        if len(ns):
            out.append("The following effects were not statistically significant: " + "; ".join(f"{F.short(r.label)} (*b* = {num(r.b)}, *p* {fmt_p(r.p)})" for _, r in ns.iterrows()) + ".")
        ns_ = R["r2_ns"][last]
        out.append(f"The fixed effects of the final model account for {num(100 * ns_['marginal'], 1)}% of the variance in {Y} (marginal *R*^{{2}}); together with the random effects, "
                   f"{num(100 * ns_['conditional'], 1)}% (conditional *R*^{{2}}; Nakagawa & Schielzeth, 2013). These are associations in observational data and do not by themselves establish causality.")
        return out


# =========================================================================== PDF backend
_SUB = str.maketrans("0123456789+−-=()aeoxhklmnpst", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜ")
_SUP = str.maketrans("0123456789+−-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿ")


def _cell_markup(text):
    """Plain text for a PDF table cell: sub/superscripts -> Unicode where available, other markup removed.
    Returns (text, italic) where italic is True when the whole cell was wrapped in *...*."""
    text = text.replace("\\*", "\x00")
    text = re.sub(r"_\{([^}]*)\}", lambda m: m.group(1).translate(_SUB) if all(c in "0123456789+−-=()aeoxhklmnpst" for c in m.group(1)) else m.group(1), text)
    text = re.sub(r"\^\{([^}]*)\}", lambda m: m.group(1).translate(_SUP) if all(c in "0123456789+−-=()n" for c in m.group(1)) else "^" + m.group(1), text)
    italic = bool(re.fullmatch(r"\s*\*[^*]+\*\s*", text))
    text = text.replace("**", "").replace("*", "")
    return text.replace("\x00", "*"), italic


class PdfReport(Report):
    """Same content as the Word report, typeset as a PDF (Times-metric Liberation Serif)."""

    SIZE, LH = 11, 16.5          # body font size and line height (pt)

    def _init_backend(self):
        import http.client as _hc
        import urllib.request as _ur
        # The browser build (Pyodide) has no ssl module. fpdf2 only references these names (for remote images, never used here).
        if not hasattr(_ur, "HTTPSHandler"):
            _ur.HTTPSHandler = _ur.HTTPHandler
        if not hasattr(_hc, "HTTPSConnection"):
            _hc.HTTPSConnection = _hc.HTTPConnection
        from fpdf import FPDF
        from fpdf.enums import TableBordersLayout, TableCellStyle
        import os

        class APA(TableBordersLayout):
            def cell_style_getter(self, row_idx, col_idx, col_pos, num_heading_rows, num_rows, num_col_idx, num_col_pos):
                return TableCellStyle(left=False, right=False, top=row_idx == 0, bottom=(row_idx <= num_heading_rows - 1) or (row_idx == num_rows - 1))
        self._apa = APA()

        class Doc(FPDF):
            def header(self_):
                if self_.page_no() > 1:
                    self_.set_font("Serif", "", 10)
                    self_.set_y(36)
                    self_.cell(0, 12, str(self_.page_no()), align="R")
                    self_.set_y(72)
        self.pdf = Doc(unit="pt", format="Letter")
        fd = os.path.join(os.path.dirname(__file__), "fonts")
        for st, f in [("", "Regular"), ("B", "Bold"), ("I", "Italic"), ("BI", "BoldItalic")]:
            self.pdf.add_font("Serif", st, os.path.join(fd, f"LiberationSerif-{f}.ttf"))
        self.pdf.set_margins(72, 72, 72)
        self.pdf.c_margin = 0
        self.pdf.set_auto_page_break(True, margin=72)
        self.pdf.set_title(self.title); self.pdf.set_author(self.author or DEV); self.pdf.set_creator(f"{APP} {VERSION}")
        self.pdf.add_page()
        self.pdf.set_font("Serif", "", self.SIZE)

    # ---- low-level writer for mini-markup (own word wrapping, so words never break across style changes)
    def _runs(self, text, size=None, italic=False, bold=False, lh=None):
        pdf = self.pdf
        size = size or self.SIZE
        lh = lh or self.LH * size / self.SIZE
        text = text.replace("\\*", "\x00")
        toks = []      # (text, style, vpos)
        for seg in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
            if not seg:
                continue
            b = seg.startswith("**") and seg.endswith("**")
            it = (not b) and seg.startswith("*") and seg.endswith("*") and len(seg) > 1
            body = seg[2:-2] if b else seg[1:-1] if it else seg
            for p_ in re.split(r"(_\{[^}]*\}|\^\{[^}]*\})", body):
                if not p_:
                    continue
                sub, sup = p_.startswith("_{"), p_.startswith("^{")
                style = ("B" if (bold or b) else "") + ("I" if (italic or it) else "")
                txt = (p_[2:-1] if (sub or sup) else p_).replace("\x00", "*")
                for w in re.split(r"(\s+)", txt):
                    if w:
                        toks.append((w, style, "SUB" if sub else "SUP" if sup else "LINE"))
        # group consecutive non-space tokens into unbreakable words
        words, cur = [], []
        for t in toks:
            if t[0].isspace():
                if cur:
                    words.append(cur); cur = []
                words.append([(" ", t[1], "LINE")])
            else:
                cur.append(t)
        if cur:
            words.append(cur)

        def width(grp):
            w = 0.0
            for t, st, vp in grp:
                pdf.set_font("Serif", st, size * (0.7 if vp != "LINE" else 1))
                w += pdf.get_string_width(t)
            return w
        right = pdf.w - pdf.r_margin
        for grp in words:
            if grp[0][0] == " ":
                if pdf.get_x() <= pdf.l_margin + 0.01:
                    continue
                pdf.set_font("Serif", grp[0][1], size)
                pdf.write(lh, " ")
                continue
            if pdf.get_x() + width(grp) > right - 1.0 and pdf.get_x() > pdf.l_margin + 1:
                pdf.ln(lh)
            for t, st, vp in grp:
                pdf.set_font("Serif", st, size)
                pdf.char_vpos = vp
                pdf.write(lh, t)
                pdf.char_vpos = "LINE"
        pdf.set_font("Serif", "", self.SIZE)

    def _need(self, h):
        pdf = self.pdf
        if pdf.get_y() + h > pdf.h - pdf.b_margin:
            pdf.add_page()

    def title_page(self):
        pdf = self.pdf
        pdf.set_y(200)
        pdf.set_font("Serif", "B", 16)
        pdf.multi_cell(0, 22, self.title, align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(18)
        pdf.set_font("Serif", "", 12)
        for ln in [self.author, self.aff]:
            if ln:
                pdf.multi_cell(0, 18, ln, align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(30)
        pdf.set_font("Serif", "I", 10.5)
        pdf.multi_cell(0, 15, f"Analysis report generated by the {APP} (version {VERSION}), developed by {DEV}", align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.multi_cell(0, 15, dt.date.today().strftime("%B %d, %Y").replace(" 0", " "), align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Serif", "", self.SIZE)
        pdf.add_page()

    def page_break(self):
        self.pdf.add_page()

    def h(self, text, level=1):
        pdf = self.pdf
        self._need(70)
        pdf.ln(8 if level == 1 else 6)
        style = {1: "B", 2: "B", 3: "BI"}[level]
        size = {1: 12.5, 2: 11.5, 3: 11}[level]
        pdf.set_font("Serif", style, size)
        pdf.multi_cell(0, 17, text, align="C" if level == 1 else "L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        pdf.set_font("Serif", "", self.SIZE)

    def _par(self, text, indent=True, size=None, italic=False, hanging=False, center=False, spacing=None):
        pdf = self.pdf
        base = pdf.l_margin
        if center:
            pdf.set_font("Serif", "I" if italic else "", size or self.SIZE)
            pdf.multi_cell(0, self.LH, re.sub(r"\*", "", text), align="C", new_x="LMARGIN", new_y="NEXT")
            return
        if hanging:
            pdf.set_x(base)
            pdf.set_left_margin(base + 36)
            self._runs(text, size=size, italic=italic)
            pdf.set_left_margin(base)
        else:
            pdf.set_x(base + (28 if indent else 0))
            self._runs(text, size=size, italic=italic)
        pdf.ln(self.LH)
        pdf.ln(3)

    def eqs(self, key):
        E = self.R["equations"][key]
        pdf = self.pdf
        base = pdf.l_margin
        for ln in E["doc"] + [E["fitted_doc"]]:
            pdf.set_left_margin(base + 28)
            pdf.set_x(base + 28)
            self._runs(ln, size=9.5, lh=13)
            pdf.ln(13)
            pdf.set_left_margin(base)
        pdf.ln(4)

    def _table(self, label, title, df, note, widths, sections, font):
        from fpdf.fonts import FontFace
        pdf = self.pdf
        rowh = font * 1.35
        # keep a table on one page when it fits; otherwise start it with at least a few rows
        est = 70 + rowh * 1.25 * (len(df) + 1) + (40 if note else 0)
        usable = pdf.h - pdf.t_margin - pdf.b_margin
        self._need(est if est < usable * 0.9 else 60 + rowh * min(len(df) + 1, 6))
        pdf.ln(4)
        pdf.set_font("Serif", "B", self.SIZE); pdf.cell(0, 15, label, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Serif", "I", self.SIZE); pdf.multi_cell(0, 15, re.sub(r"\*", "", title), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        pdf.set_font("Serif", "", font)
        total = pdf.w - pdf.l_margin - pdf.r_margin
        ws = [w * 72 for w in widths]
        sc = total / sum(ws) if sum(ws) > total else 1.0
        ws = [w * sc for w in ws]
        # long-text columns (e.g., hypothesis statements, evidence) are left-aligned; numbers are centred
        lens = [df.iloc[:, j].astype(str).str.len().mean() if len(df) else 0 for j in range(df.shape[1])]
        align = ["LEFT"] + ["LEFT" if lens[j] > 28 else "CENTER" for j in range(1, df.shape[1])]
        with pdf.table(col_widths=ws, width=sum(ws), borders_layout=self._apa, markdown=False, text_align=align, line_height=rowh,
                       headings_style=FontFace(emphasis=""), padding=(1.5, 3, 1.5, 3), first_row_as_headings=True, align="LEFT") as t:
            hr = t.row()
            for c in df.columns:
                tx, it = _cell_markup(str(c))
                hr.cell(tx, style=FontFace(emphasis="ITALICS") if it else None)
            for i, (_, row) in enumerate(df.iterrows()):
                r_ = t.row()
                for j, v in enumerate(row.values):
                    txt = "" if (v is None or (isinstance(v, float) and np.isnan(v))) else str(v)
                    if j == 0 and txt.startswith("  "):
                        txt = "   " + txt.lstrip()
                    tx, it = _cell_markup(txt)
                    r_.cell(tx, style=FontFace(emphasis="ITALICS") if it else None)
        if note:
            pdf.ln(3)
            base = pdf.l_margin
            pdf.set_x(base)
            self._runs("*Note.* " + note, size=9, lh=11.5)
            pdf.ln(11.5)
        pdf.ln(8)
        pdf.set_font("Serif", "", self.SIZE)

    def _figure(self, label, title, png, note, width):
        from PIL import Image
        pdf = self.pdf
        im = Image.open(io.BytesIO(png))
        total = pdf.w - pdf.l_margin - pdf.r_margin
        w = min(width * 72, total)
        h = w * im.height / im.width
        self._need(h + 50 + (12 * (2 + len(note) // 110) if note else 0))
        pdf.ln(4)
        pdf.set_font("Serif", "B", self.SIZE); pdf.cell(0, 15, label, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Serif", "I", self.SIZE); pdf.multi_cell(0, 15, title, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        pdf.image(io.BytesIO(png), x=pdf.l_margin + (total - w) / 2, w=w, h=h)
        if note:
            pdf.ln(3)
            pdf.set_x(pdf.l_margin)
            self._runs("*Note.* " + note, size=9, lh=11.5)
            pdf.ln(11.5)
        pdf.ln(8)
        pdf.set_font("Serif", "", self.SIZE)

    def finish(self) -> bytes:
        return bytes(self.pdf.output())


def build_report(eng, **kw) -> bytes:
    return Report(eng, **kw).build()


def build_pdf(eng, **kw) -> bytes:
    return PdfReport(eng, **kw).build()


def build_excel(eng) -> bytes:
    R, e = eng.R, eng
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.concat([R["desc_l1"], R["desc_l2"]]).to_excel(xw, sheet_name="Descriptives", index=False)
        R["corr_l1"].to_excel(xw, sheet_name="Correlations_L1")
        R["corr_l2"].to_excel(xw, sheet_name="Correlations_L2")
        for k, m in R["models"].items():
            t = m["table"].copy()
            t = t[["label", "term", "b", "se", "z", "p", "lo", "hi"]]
            t.to_excel(xw, sheet_name=f"{k}_fixed", index=False)
            vc = pd.DataFrame([dict(component="sigma2 (within)", estimate=m["vc"]["sigma2"])] +
                              [dict(component=f"tau {kk}", estimate=v) for kk, v in m["vc"]["tau"].items()] +
                              [dict(component=f"cov {a} , {b}", estimate=v) for (a, b), v in m["vc"]["cov"].items()])
            vc.to_excel(xw, sheet_name=f"{k}_random", index=False)
        R["comparison"].to_excel(xw, sheet_name="Model_comparison", index=False)
        pd.DataFrame([dict(model=k, **v) for k, v in R["r2_ns"].items()]).to_excel(xw, sheet_name="R2", index=False)
        if R["aggregation"]:
            pd.DataFrame([{k: v for k, v in a.items() if k not in ("rwg_table", "criteria", "items")} for a in R["aggregation"]]).to_excel(xw, sheet_name="Aggregation", index=False)
            for a in R["aggregation"]:
                if "rwg_table" in a:
                    a["rwg_table"].to_excel(xw, sheet_name=f"rwg_{a['name']}"[:31], index=False)
        R["null"]["eb"].to_excel(xw, sheet_name="EB_group_means", index=False)
        if R["probing"]:
            pd.DataFrame([dict(interaction=f"{p['x_label']} x {p['w_label']}", **s) for p in R["probing"] for s in p["simple"]]).to_excel(xw, sheet_name="Simple_slopes", index=False)
        if R.get("hypotheses"):
            pd.DataFrame([dict(id=h["id"], hypothesis=h["text"], type=h["type"], direction=h["direction"], model=h.get("model"), parameter=h.get("param"),
                               estimate=(h["est"]["b"] if h.get("est") else h.get("tau")), se=(h["est"]["se"] if h.get("est") else None),
                               p=h.get("p_used"), one_tailed=h.get("one_tailed"), verdict=h["verdict"], reason=h.get("reason")) for h in R["hypotheses"]]
                         ).to_excel(xw, sheet_name="Hypotheses", index=False)
        A = R["assumptions"]
        if "dfbetas" in A:
            A["dfbetas"].rename(columns=lambda c: e.lab.get(c, c)).to_excel(xw, sheet_name="DFBETAS_by_group")
    return buf.getvalue()


def short(lbl):
    return F.short(lbl)
