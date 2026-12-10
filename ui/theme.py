"""Thème visuel : couleurs, CSS léger et en-tête commun à toutes les pages."""
from html import escape

import streamlit as st

from . import texts

PRIMARY = "#1F4E79"
INK = "#1B2733"
MUTED = "#52606D"
LINE = "#D9E0E7"
SURFACE = "#F3F6F9"

# Couleurs de décision : toujours accompagnées d'une icône et d'un libellé.
TONES = {
    "covered": ("#0F5C2A", "#E7F4EA", "#2E8B47"),
    "not-covered": ("#9B1C1F", "#FCEBEA", "#D64545"),
    "human": ("#7A4100", "#FFF3DF", "#D9822B"),
    "verify": ("#4F2F9E", "#F1ECFB", "#7E5BD6"),
    "low": ("#0F5C2A", "#E7F4EA", "#2E8B47"),
    "medium": ("#7A4100", "#FFF3DF", "#D9822B"),
    "high": ("#9B1C1F", "#FCEBEA", "#D64545"),
    "unknown": ("#3E4C59", "#EEF1F4", "#7B8794"),
}

LOGO = (
    '<svg class="cs-logo" viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">'
    '<path d="M20 3 L34 8 V19 C34 28 28 34 20 37 C12 34 6 28 6 19 V8 Z" fill="#1F4E79"/>'
    '<path d="M13 20 L18 25 L28 14" fill="none" stroke="#FFFFFF" stroke-width="3.2" '
    'stroke-linecap="round" stroke-linejoin="round"/></svg>'
)

CSS = """
<style>
:root { --cs-primary: #1F4E79; --cs-ink: #1B2733; --cs-muted: #52606D; --cs-line: #D9E0E7;
        --cs-surface: #F3F6F9; }
.block-container { padding-top: 1.6rem; max-width: 1280px; }
.cs-header { display: flex; align-items: center; gap: .9rem; padding: .2rem 0 .9rem;
             border-bottom: 1px solid var(--cs-line); margin-bottom: 1.1rem; flex-wrap: wrap; }
.cs-header .cs-name { font-size: 1.55rem; font-weight: 700; color: var(--cs-ink); line-height: 1.1; }
.cs-header .cs-sub { color: var(--cs-muted); font-size: .98rem; }
.cs-header .cs-brand { margin-left: auto; font-size: .82rem; color: var(--cs-muted);
                       border: 1px solid var(--cs-line); border-radius: 999px; padding: .2rem .7rem; }
.cs-disclaimer { display: flex; gap: .6rem; align-items: flex-start; background: #FFF8E6;
                 border: 1px solid #E8C468; border-left: 5px solid #B7791F; color: #5C3D00;
                 border-radius: 8px; padding: .7rem .9rem; margin: .4rem 0 1rem; font-size: .95rem; }
.cs-term { text-decoration: underline dotted; text-underline-offset: 3px; cursor: help; }
.cs-card { background: #FFFFFF; border: 1px solid var(--cs-line); border-radius: 10px;
           padding: 1rem 1.1rem; height: 100%; }
.cs-card h4 { margin: 0 0 .4rem; font-size: 1.02rem; color: var(--cs-ink); }
.cs-muted { color: var(--cs-muted); font-size: .88rem; }
.cs-decision { display: flex; gap: 1rem; align-items: center; border-radius: 12px;
               padding: 1.1rem 1.3rem; border: 2px solid; margin-bottom: 1rem; }
.cs-decision .cs-icon { font-size: 1.9rem; width: 3.2rem; height: 3.2rem; border-radius: 50%;
                        display: flex; align-items: center; justify-content: center; flex: none;
                        background: #FFFFFF; border: 2px solid; font-weight: 700; }
.cs-decision .cs-label { font-size: .8rem; font-weight: 700; letter-spacing: .06em;
                         text-transform: uppercase; }
.cs-decision .cs-sentence { font-size: 1.25rem; font-weight: 600; color: var(--cs-ink); margin-top: .15rem; }
.cs-decision .cs-route { font-size: .9rem; color: var(--cs-muted); margin-top: .25rem; }
.cs-amounts { width: 100%; border-collapse: collapse; font-size: .97rem; }
.cs-amounts td { padding: .42rem .2rem; border-bottom: 1px solid var(--cs-line); }
.cs-amounts td:last-child { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.cs-amounts tr.cs-total td { border-bottom: none; font-weight: 700; font-size: 1.08rem; padding-top: .6rem; }
.cs-gauge { display: flex; gap: 3px; margin: .5rem 0 .2rem; position: relative; height: 14px; }
.cs-gauge span { height: 14px; border-radius: 3px; }
.cs-gauge .cs-marker { position: absolute; top: -5px; width: 4px; height: 24px; background: var(--cs-ink);
                       border-radius: 2px; border: 1px solid #FFFFFF; }
.cs-gauge-scale { display: flex; justify-content: space-between; font-size: .78rem; color: var(--cs-muted); }
.cs-pill { display: inline-flex; gap: .35rem; align-items: center; border-radius: 999px;
           padding: .18rem .65rem; font-size: .85rem; font-weight: 600; border: 1px solid; }
.cs-chip { display: inline-block; border: 1px solid var(--cs-line); background: var(--cs-surface);
           border-radius: 6px; padding: .05rem .45rem; font-size: .8rem; color: var(--cs-ink); margin: .15rem .25rem 0 0; }
.cs-point { border-left: 4px solid #D9822B; background: #FFFBF4; border-radius: 6px;
            padding: .55rem .8rem; margin: .45rem 0; }
.cs-point b { color: var(--cs-ink); }
.cs-ev { border: 1px solid var(--cs-line); border-radius: 10px; padding: .85rem 1rem; margin-bottom: .8rem;
         background: #FFFFFF; }
.cs-ev .cs-ev-head { display: flex; justify-content: space-between; align-items: center; gap: .5rem;
                     font-weight: 700; color: var(--cs-ink); }
.cs-ev p { margin: .45rem 0; color: var(--cs-ink); }
.cs-bar { background: #E4E9EE; border-radius: 4px; height: 8px; overflow: hidden; margin: .25rem 0 .2rem; }
.cs-bar > span { display: block; height: 8px; background: var(--cs-primary); border-radius: 4px; }
.cs-badge-ok { display: inline-flex; align-items: center; gap: .3rem; color: #0F5C2A; background: #E7F4EA;
               border: 1px solid #2E8B47; border-radius: 999px; padding: .12rem .6rem; font-size: .82rem;
               font-weight: 600; }
.cs-badge-ko { display: inline-flex; align-items: center; gap: .3rem; color: #9B1C1F; background: #FCEBEA;
               border: 1px solid #D64545; border-radius: 999px; padding: .12rem .6rem; font-size: .82rem;
               font-weight: 600; }
.cs-levels { display: flex; gap: .35rem; margin-top: .45rem; flex-wrap: wrap; }
.cs-levels span { font-size: .78rem; border-radius: 6px; padding: .1rem .45rem; border: 1px solid var(--cs-line); }
.cs-levels span.on { background: #E7F4EA; border-color: #2E8B47; color: #0F5C2A; }
.cs-levels span.off { background: #F3F4F6; color: #6B7280; text-decoration: line-through; }
.cs-timeline { display: flex; gap: 0; align-items: stretch; flex-wrap: wrap; margin: .5rem 0; }
.cs-step { flex: 1 1 130px; text-align: center; position: relative; padding: 0 .3rem; }
.cs-step .cs-dot { width: 2.1rem; height: 2.1rem; border-radius: 50%; margin: 0 auto .35rem;
                   background: var(--cs-primary); color: #FFFFFF; display: flex; align-items: center;
                   justify-content: center; font-weight: 700; position: relative; z-index: 1; }
.cs-step:not(:last-child)::after { content: ""; position: absolute; top: 1.05rem; left: 50%; width: 100%;
                                   height: 2px; background: #9FB3C8; }
.cs-step .cs-step-name { font-size: .86rem; font-weight: 600; color: var(--cs-ink); }
.cs-step .cs-step-time { font-size: .8rem; color: var(--cs-muted); font-variant-numeric: tabular-nums; }
.cs-letter { background: #FFFFFF; border: 1px solid var(--cs-line); border-radius: 8px; padding: 1.2rem 1.4rem;
             white-space: pre-wrap; font-family: Georgia, "Times New Roman", serif; font-size: 1rem;
             line-height: 1.55; color: var(--cs-ink); }
.cs-how { display: flex; gap: 1rem; flex-wrap: wrap; }
.cs-how .cs-card { flex: 1 1 220px; }
.cs-how .cs-num { display: inline-flex; width: 1.7rem; height: 1.7rem; border-radius: 50%; align-items: center;
                  justify-content: center; background: var(--cs-primary); color: #FFFFFF; font-weight: 700;
                  margin-right: .4rem; }
.cs-kpi { background: var(--cs-surface); border-radius: 10px; padding: .85rem 1rem; border: 1px solid var(--cs-line);
          min-height: 7.4rem; }
.cs-kpi .cs-kpi-value { font-size: 1.7rem; font-weight: 700; color: var(--cs-ink); font-variant-numeric: tabular-nums; }
.cs-kpi .cs-kpi-label { font-size: .88rem; color: var(--cs-muted); }
.cs-flow { display: flex; align-items: center; flex-wrap: wrap; gap: .35rem; margin: .5rem 0 1rem; }
.cs-flow .cs-box { border: 1px solid var(--cs-primary); background: #EEF3F8; color: var(--cs-ink); border-radius: 8px;
                   padding: .45rem .7rem; font-size: .88rem; font-weight: 600; }
.cs-flow .cs-arrow { color: var(--cs-muted); font-weight: 700; }
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def header():
    st.markdown(
        f'<div class="cs-header">{LOGO}<div><div class="cs-name">{texts.PRODUCT}</div>'
        f'<div class="cs-sub">{texts.SUBTITLE}</div></div>'
        f'<div class="cs-brand">{texts.BRAND_LINE}</div></div>',
        unsafe_allow_html=True,
    )


def disclaimer():
    st.markdown(f'<div class="cs-disclaimer" role="note"><span aria-hidden="true">⚠️</span>'
                f'<span><b>Avertissement.</b> {escape(texts.DISCLAIMER)}</span></div>',
                unsafe_allow_html=True)


def tone(name):
    return TONES[name]
