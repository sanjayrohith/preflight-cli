#!/usr/bin/env python3
"""Render the animated README demo (light + dark) for clearedforpush.

Frames are emitted as SVG, rasterised with rsvg-convert, and assembled into a
GIF with ffmpeg (palettegen/paletteuse).

    python3 scripts/make-demo.py            # both themes -> assets/
    python3 scripts/make-demo.py --theme dark --still 250

Requires: rsvg-convert (librsvg), ffmpeg, JetBrains Mono Nerd Font.
"""

import argparse
import math
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

# ---------------------------------------------------------------- constants --

FPS = 25
W, H = 760, 520
SCALE = 2

MONO = "JetBrainsMono Nerd Font Mono, JetBrains Mono, monospace"
FS = 13.0
CW = FS * 0.6          # JetBrains Mono advance width = 0.6em
LH = 17.0

WX, WY, WW, WH = 24, 64, 712, 412
TITLEBAR = 30
BODY_TOP = WY + TITLEBAR + 10
BODY_H = WH - TITLEBAR - 12
ROWS_VISIBLE = int(BODY_H // LH)
TX = WX + 20

BOLT = ""        # nf-fa-bolt
GIT_BRANCH = ""  # nf-dev-git_branch
GITHUB = ""      # nf-fa-github
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

DARK = {
    "bg": "#080b10", "grid": "#0f141d",
    "panel": "#0f141c", "panel_top": "#141b24", "border": "#242c38",
    "text": "#c9d1d9", "dim": "#767e89", "faint": "#3b444f",
    "cyan": "#5bc8d8", "green": "#4ec96a", "red": "#ff6f66",
    "yellow": "#e3b341", "accent": "#e0a458", "track": "#1c232d",
    "shadow": "#000000", "shadow_op": "0.55",
}

LIGHT = {
    "bg": "#f4f6f9", "grid": "#e6eaf0",
    "panel": "#ffffff", "panel_top": "#f2f5f8", "border": "#d3dae3",
    "text": "#1f2530", "dim": "#6a7280", "faint": "#b6bec9",
    "cyan": "#0d7c8e", "green": "#17803d", "red": "#cf2f28",
    "yellow": "#9a6700", "accent": "#b26a1a", "track": "#e2e7ee",
    "shadow": "#8792a6", "shadow_op": "0.30",
}

# ------------------------------------------------------------------ easings --


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def ease_out(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    t = clamp(t)
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ------------------------------------------------------------- text/segments --


def S(text, color="text", weight=400):
    return (text, color, weight)


def row_svg(segs, x, y, alpha, C, dx=0.0):
    """Render one monospace row from coloured segments on a fixed cell grid."""
    if alpha <= 0.004:
        return ""
    out = []
    col = 0
    for text, color, weight in segs:
        if text.strip():
            fx = x + col * CW + dx
            w = f' font-weight="{weight}"' if weight != 400 else ""
            out.append(
                f'<text x="{fx:.2f}" y="{y:.2f}" fill="{C[color]}"'
                f' opacity="{alpha:.3f}"{w}>{esc(text)}</text>'
            )
        col += len(text)
    return "".join(out)


# ------------------------------------------------------------ terminal model --

BOX_W = 54


def box_top(ch_l, ch_r, color, weight=400):
    return [S(ch_l + "─" * BOX_W + ch_r, color, weight)]


def banner_rows():
    c = "cyan"
    return [
        [S("╔" + "═" * BOX_W + "╗", c)],
        [S("║" + "CLEARED FOR PUSH".center(BOX_W) + "║", c, 700)],
        [S("║" + "Pre-push Merge Conflict Predictor".center(BOX_W) + "║", c)],
        [S("╚" + "═" * BOX_W + "╝", c)],
    ]


def verdict_rows(title, msg, color):
    return [
        box_top("╭", "╮", color),
        [S("│" + title.center(BOX_W) + "│", color, 800)],
        [S("│" + " " * BOX_W + "│", color)],
        [S("│" + msg.center(BOX_W) + "│", color)],
        box_top("╰", "╯", color),
    ]


class Buffer:
    """A terminal screen: rows revealed over time, with smooth auto-scroll."""

    def __init__(self):
        self.rows = []          # dicts: t, segs|fn, grp
        self.groups = {}        # gid -> dict(t, kind, span)
        self.scroll = 0.0
        self.kill = None        # frame at which the screen is cleared

    def add(self, t, segs, grp=None):
        self.rows.append({"t": t, "segs": segs, "fn": None, "grp": grp})

    def add_dyn(self, t, fn):
        self.rows.append({"t": t, "segs": None, "fn": fn, "grp": None})

    def add_block(self, t, rows, kind="unfold", stagger=0):
        gid = len(self.groups) + 1
        self.groups[gid] = {"t": t, "kind": kind}
        for i, r in enumerate(rows):
            self.add(t + i * stagger, r, gid)
        return gid

    def n_visible(self, f):
        return sum(1 for r in self.rows if f >= r["t"])

    def step_scroll(self, f):
        target = max(0.0, self.n_visible(f) - ROWS_VISIBLE)
        self.scroll += (target - self.scroll) * 0.28
        if abs(target - self.scroll) < 0.004:
            self.scroll = target

    def render(self, f, C, alpha=1.0):
        if alpha <= 0.004:
            return ""
        out = []
        for i, r in enumerate(self.rows):
            if f < r["t"]:
                continue
            y = BODY_TOP + (i - self.scroll) * LH + 12.0
            if y < WY + TITLEBAR - LH or y > WY + WH + LH:
                continue
            age = f - r["t"]
            a = ease_out(age / 5.0)
            dy = (1 - a) * 5.0
            dx = 0.0
            clip = ""
            grp = self.groups.get(r["grp"]) if r["grp"] else None
            if grp:
                gage = f - grp["t"]
                if grp["kind"] == "unfold":
                    p = ease_out(gage / 7.0)
                    a = clamp(gage / 4.0)
                    dy = 0.0
                    half = (BOX_W + 2) * CW / 2 * p
                    cx = TX + (BOX_W + 2) * CW / 2
                    clip = (
                        f'<clipPath id="cl{r["grp"]}_{i}">'
                        f'<rect x="{cx - half:.2f}" y="{y - 14:.2f}"'
                        f' width="{half * 2:.2f}" height="18"/></clipPath>'
                    )
                elif grp["kind"] == "shake":
                    p = ease_out(gage / 6.0)
                    a = clamp(gage / 4.0)
                    dy = 0.0
                    dx = math.sin(gage * 1.5) * 5.0 * (1 - clamp(gage / 12.0))
            segs = r["fn"](f) if r["fn"] else r["segs"]
            body = row_svg(segs, TX, y + dy, a * alpha, C, dx)
            if clip and body:
                out.append(clip + f'<g clip-path="url(#cl{r["grp"]}_{i})">{body}</g>')
            else:
                out.append(body)
        return "".join(out)


# -------------------------------------------------------------- the timeline --

PROMPT_DIR = "~/api-service"
BRANCH = "feature/checkout-flow"


def typed_row(prompt, cmd, t_start, t_enter):
    """Row factory: prompt + progressively typed command + blinking cursor."""

    def fn(f):
        n = int(clamp((f - t_start) / 1.0, 0, len(cmd)))
        segs = [S(prompt + " ", "dim"), S("❯ ", "accent", 700), S(cmd[:n], "text")]
        if f < t_enter:
            blink = n >= len(cmd) and ((f - t_start) % 10) >= 6
            segs.append(S(" " if blink else "█", "accent"))
        return segs

    return fn


def spin_row(msg, t0, t_done, indent="  "):
    def fn(f):
        if f < t_done:
            ch = SPINNER[int(f - t0) % len(SPINNER)]
            return [S(indent + ch + " ", "accent"), S(msg + "...", "text")]
        return [S(indent + BOLT + " ", "yellow"), S(msg + "...", "dim")]

    return fn


def build():
    """Returns (total_frames, scenes) where scenes drive every frame."""
    tl = {}

    # ---- scene 1: title card
    tl["title_in"] = 0
    tl["title_out"] = 46
    T_TERM = 48

    b1 = Buffer()
    t = T_TERM + 10
    cmd1 = "clearedforpush check --stats"
    t_enter = t + len(cmd1) + 8
    b1.add_dyn(t, typed_row(PROMPT_DIR, cmd1, t + 4, t_enter))
    t = t_enter + 3

    b1.add(t, [])
    b1.add_block(t + 1, banner_rows(), "unfold")
    t += 9
    b1.add(t, [])
    b1.add_dyn(t + 1, spin_row("Detecting current branch", t + 1, t + 8))
    b1.add_dyn(t + 8, spin_row("Detecting base branch", t + 8, t + 14))
    t += 15
    b1.add(t, [])
    b1.add(t + 1, [S("     Current Branch: ", "text", 700), S(BRANCH, "cyan")])
    b1.add(t + 3, [S("        Base Branch: ", "text", 700), S("main", "cyan")])
    t += 6
    b1.add(t, [])
    b1.add_dyn(t + 1, spin_row("Fetching latest from origin", t + 1, t + 14))
    b1.add_dyn(t + 14, spin_row("Gathering statistics", t + 14, t + 21))
    t += 23
    b1.add(t, [])
    b1.add(t + 1, [S("  ▌ ", "accent"), S("Branch Statistics", "cyan", 700)])
    b1.add(t + 2, [S("  " + "─" * 50, "faint")])
    b1.add(t + 4, [S("  ↑ 3 ahead", "green"), S("   ", "text"),
                   S("↓ 2 behind", "yellow")])
    b1.add(t + 6, [S("  ▤  ", "dim"), S("5", "cyan"), S(" files changed", "text")])
    b1.add(t + 8, [S("  ±  ", "dim"), S("+256", "green"), S("  ", "text"),
                   S("-512", "red")])
    t += 11
    b1.add(t, [])
    b1.add_dyn(t + 1, spin_row("Simulating merge", t + 1, t + 15))
    t += 16
    b1.add(t, [])
    T_OK = t + 1
    b1.add_block(T_OK, verdict_rows("CLEAR FOR TAKEOFF",
                                    "No conflicts detected. Safe to push!",
                                    "green"), "unfold")
    t += 9
    b1.add(t, [])
    b1.add(t + 1, [S("  " + BRANCH, "cyan"), S("  →  ", "dim"), S("main", "cyan")])
    T_CLEAR = t + 24
    b1.kill = T_CLEAR

    # ---- run 2: the conflict path
    b2 = Buffer()
    t = T_CLEAR + 8
    T_RUN2 = t
    cmd2 = "clearedforpush check"
    t_enter = t + len(cmd2) + 7
    b2.add_dyn(t, typed_row(PROMPT_DIR, cmd2, t + 3, t_enter))
    t = t_enter + 3
    b2.add(t, [])
    b2.add_block(t + 1, banner_rows(), "unfold")
    t += 8
    b2.add(t, [])
    b2.add_dyn(t + 1, spin_row("Detecting current branch", t + 1, t + 6))
    b2.add_dyn(t + 6, spin_row("Fetching latest from origin", t + 6, t + 14))
    t += 15
    b2.add(t, [])
    b2.add(t + 1, [S("     Current Branch: ", "text", 700), S("feature/pricing", "cyan")])
    b2.add(t + 3, [S("        Base Branch: ", "text", 700), S("main", "cyan")])
    t += 6
    b2.add(t, [])
    b2.add_dyn(t + 1, spin_row("Simulating merge", t + 1, t + 13))
    t += 14
    b2.add(t, [])
    T_BAD = t + 1
    b2.add_block(T_BAD, verdict_rows("CONFLICT ALERT - HOLD FOR CLEARANCE",
                                     "Merge conflicts detected. Resolve before pushing.",
                                     "red"), "shake")
    t += 8
    b2.add(t, [])
    b2.add(t + 1, [S("  Conflicting files:", "yellow", 700)])
    b2.add(t + 4, [S("    ✗ ", "red"), S("src/auth.rs", "red")])
    b2.add(t + 7, [S("    ✗ ", "red"), S("src/api/routes.rs", "red")])
    t += 10
    b2.add(t, [])
    b2.add(t + 1, [S("  Tip: Rebase or merge to resolve conflicts", "dim")])
    t += 6
    b2.add(t, [])
    cmd3 = "echo $?"
    t_enter = t + len(cmd3) + 8
    b2.add_dyn(t + 1, typed_row(PROMPT_DIR, cmd3, t + 4, t_enter))
    b2.add(t_enter + 4, [S("1", "red", 700)])
    T_EXIT = t_enter + 4
    t = t_enter + 20

    tl.update(dict(T_TERM=T_TERM, T_OK=T_OK, T_CLEAR=T_CLEAR, T_RUN2=T_RUN2,
                   T_BAD=T_BAD, T_EXIT=T_EXIT))
    T_TERM_END = t
    T_OUTRO = T_TERM_END + 6
    total = T_OUTRO + 82
    tl["T_TERM_END"] = T_TERM_END
    tl["T_OUTRO"] = T_OUTRO
    tl["total"] = total
    return tl, b1, b2


TL, BUF1, BUF2 = build()
TOTAL = TL["total"]

CAPTIONS = [
    (TL["T_TERM"] + 8, "ONE COMMAND, BEFORE YOU PUSH"),
    (TL["T_OK"] - 6, "MERGE SIMULATED LOCALLY · NOTHING TOUCHED"),
    (TL["T_RUN2"] - 2, "WHEN IT ISN'T CLEAR, YOU KNOW NOW"),
    (TL["T_BAD"] + 2, "EXIT 1 · THE PRE-PUSH HOOK BLOCKS IT"),
]


# ------------------------------------------------------------------ chrome ----


def defs(C):
    return (
        "<defs>"
        f'<filter id="sh" x="-30%" y="-30%" width="160%" height="180%">'
        f'<feGaussianBlur stdDeviation="9"/></filter>'
        f'<filter id="glow" x="-40%" y="-120%" width="180%" height="340%">'
        f'<feGaussianBlur stdDeviation="11"/></filter>'
        f'<clipPath id="body"><rect x="{WX + 1}" y="{BODY_TOP - 2}"'
        f' width="{WW - 2}" height="{WY + WH - BODY_TOP + 1}"/></clipPath>'
        "</defs>"
    )


def background(C, f):
    # Static: a moving background would defeat the GIF's inter-frame diffing.
    parts = [f'<rect width="{W}" height="{H}" fill="{C["bg"]}"/>']
    for i in range(0, W // 34 + 1):
        parts.append(f'<rect x="{i * 34}" y="0" width="1" height="{H}"'
                     f' fill="{C["grid"]}" opacity="0.55"/>')
    return "".join(parts)


def wordmark(C, f, alpha=1.0):
    if alpha <= 0.004:
        return ""
    return (
        f'<g opacity="{alpha:.3f}">'
        f'<text x="26" y="36" font-size="13" font-weight="800" fill="{C["accent"]}">'
        f'▲</text>'
        f'<text x="44" y="36" font-size="13" font-weight="700" fill="{C["text"]}"'
        f' letter-spacing="0.4">clearedforpush</text></g>'
    )


def caption(C, f):
    text, alpha = "", 0.0
    for i, (start, txt) in enumerate(CAPTIONS):
        end = CAPTIONS[i + 1][0] if i + 1 < len(CAPTIONS) else TL["T_TERM_END"]
        if start <= f < end:
            text = txt
            alpha = min(ease_out((f - start) / 6.0), ease_out((end - f) / 5.0))
    if not text:
        return ""
    return (
        f'<text x="{W - 26}" y="36" text-anchor="end" font-size="9.5"'
        f' font-weight="600" letter-spacing="1.7" fill="{C["dim"]}"'
        f' opacity="{alpha:.3f}">{esc(text)}</text>'
    )


def progress(C, f):
    p = (f + 1) / TOTAL
    x, y, w = 26, 500, W - 52
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="2.5" rx="1.25"'
        f' fill="{C["track"]}"/>'
        f'<rect x="{x}" y="{y}" width="{w * p:.1f}" height="2.5" rx="1.25"'
        f' fill="{C["accent"]}" opacity="0.85"/>'
    )


def window_chrome(C, alpha, dy, scale):
    cx, cy = WX + WW / 2, WY + WH / 2
    tr = (f'translate({cx:.1f},{cy:.1f}) scale({scale:.4f})'
          f' translate({-cx:.1f},{-cy + dy:.1f})')
    dots = ""
    for i, col in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        dots += (f'<circle cx="{WX + 22 + i * 16}" cy="{WY + 15}" r="4.2"'
                 f' fill="{col}" opacity="0.9"/>')
    return (
        f'<g opacity="{alpha:.3f}" transform="{tr}">'
        f'<rect x="{WX + 6}" y="{WY + 12}" width="{WW - 12}" height="{WH}" rx="12"'
        f' fill="{C["shadow"]}" opacity="{C["shadow_op"]}" filter="url(#sh)"/>'
        f'<rect x="{WX}" y="{WY}" width="{WW}" height="{WH}" rx="11"'
        f' fill="{C["panel"]}" stroke="{C["border"]}" stroke-width="1"/>'
        f'<path d="M{WX} {WY + 11} a11 11 0 0 1 11 -11 h{WW - 22} a11 11 0 0 1 11 11'
        f' v{TITLEBAR - 11} h{-WW} z" fill="{C["panel_top"]}"/>'
        f'<rect x="{WX}" y="{WY + TITLEBAR}" width="{WW}" height="1"'
        f' fill="{C["border"]}"/>'
        f'{dots}'
        f'<text x="{WX + WW / 2}" y="{WY + 19}" text-anchor="middle" font-size="10.5"'
        f' fill="{C["dim"]}">{esc(PROMPT_DIR)}  ·  clearedforpush</text>',
        "</g>", tr,
    )


# ------------------------------------------------------------------- scenes --


def scene_title(C, f):
    a_in = ease_out((f - 2) / 12.0)
    a_out = 1 - ease_in_out((f - TL["title_out"] + 12) / 12.0)
    a = clamp(min(a_in, a_out))
    if a <= 0.004:
        return ""
    lift = (1 - a_out) * 14
    cx = W / 2
    rule = ease_out((f - 1) / 16.0) * 150
    ls = 9.0 * (1 - ease_out((f - 3) / 18.0)) + 0.6
    a2 = ease_out((f - 11) / 10.0) * a
    a3 = ease_out((f - 17) / 10.0) * a
    a4 = ease_out((f - 24) / 10.0) * a
    return (
        f'<g opacity="{a:.3f}" transform="translate(0,{-lift:.1f})">'
        f'<rect x="{cx - rule:.1f}" y="162" width="{rule * 2:.1f}" height="1.6"'
        f' fill="{C["accent"]}" opacity="0.55"/>'
        f'<text x="{cx}" y="234" text-anchor="middle" font-size="38" font-weight="800"'
        f' letter-spacing="{ls:.2f}" fill="{C["text"]}">clearedforpush</text>'
        f'<text x="{cx}" y="278" text-anchor="middle" font-size="16" font-weight="600"'
        f' letter-spacing="0.6" fill="{C["accent"]}" opacity="{a2 / max(a, .001):.3f}">'
        f'Know before you push.</text>'
        f'<text x="{cx}" y="308" text-anchor="middle" font-size="12"'
        f' fill="{C["dim"]}" opacity="{a3 / max(a, .001):.3f}">'
        f'Catch merge conflicts locally in about a second,</text>'
        f'<text x="{cx}" y="326" text-anchor="middle" font-size="12"'
        f' fill="{C["dim"]}" opacity="{a3 / max(a, .001):.3f}">'
        f'instead of 20 minutes later in CI.</text>'
        f'<text x="{cx}" y="368" text-anchor="middle" font-size="10.5"'
        f' letter-spacing="1.6" fill="{C["faint"]}"'
        f' opacity="{a4 / max(a, .001):.3f}">'
        f'RUST · READ-ONLY · GIT MERGE-TREE</text>'
        f'</g>'
    )


def scene_terminal(C, f):
    t0, t1 = TL["T_TERM"], TL["T_TERM_END"]
    a = clamp(min(ease_out((f - t0) / 10.0), ease_in_out((t1 + 8 - f) / 10.0)))
    if a <= 0.004:
        return ""
    p_in = ease_out((f - t0) / 12.0)
    head, tail, _ = window_chrome(C, a, (1 - p_in) * 12, 0.985 + 0.015 * p_in)

    BUF1.step_scroll(f)
    BUF2.step_scroll(f)
    k = BUF1.kill
    a1 = 1.0 if f < k else clamp(1 - (f - k) / 5.0)
    inner = BUF1.render(f, C, a1) + BUF2.render(f, C)

    glow = ""
    for gt, col in ((TL["T_OK"], "green"), (TL["T_BAD"], "red")):
        buf = BUF1 if col == "green" else BUF2
        ga = (ease_out((f - gt) / 6.0) * clamp(1 - (f - gt - 26) / 22.0) * 0.30
              * (a1 if buf is BUF1 else 1.0))
        if ga > 0.004:
            idx = next(i for i, r in enumerate(buf.rows) if r["t"] == gt)
            y = BODY_TOP + (idx - buf.scroll) * LH
            glow += (f'<rect x="{TX - 4}" y="{y - 4:.1f}"'
                     f' width="{(BOX_W + 2) * CW + 8:.1f}" height="{5 * LH:.1f}"'
                     f' rx="10" fill="{C[col]}" opacity="{ga:.3f}"'
                     f' filter="url(#glow)"/>')

    chip = ""
    ca = ease_out((f - TL["T_OK"] - 8) / 8.0) * clamp(1 - (f - TL["T_CLEAR"] + 6) / 6.0)
    if ca > 0.004:
        cxr = WX + WW - 20
        chip = (
            f'<g opacity="{ca:.3f}">'
            f'<rect x="{cxr - 92}" y="{WY + WH - 44}" width="92" height="24" rx="12"'
            f' fill="{C["green"]}" opacity="0.13"/>'
            f'<text x="{cxr - 46}" y="{WY + WH - 27.5}" text-anchor="middle"'
            f' font-size="11" font-weight="700" fill="{C["green"]}">'
            f'{BOLT}  0.9s total</text></g>'
        )

    return (head + f'<g clip-path="url(#body)">{glow}<g font-family="{MONO}"'
            f' font-size="{FS}" xml:space="preserve">{inner}</g></g>' + chip + tail)


def scene_outro(C, f):
    t0 = TL["T_OUTRO"]
    a = clamp(min(ease_out((f - t0) / 10.0), ease_in_out((TOTAL - 4 - f) / 10.0)))
    if a <= 0.004:
        return ""
    cx = W / 2
    bw, bh = 546, 96
    bx, by = cx - bw / 2, 250
    st = lambda d: ease_out((f - t0 - d) / 9.0)  # noqa: E731
    lift = (1 - ease_out((f - t0) / 14.0)) * 10
    return (
        f'<g opacity="{a:.3f}" transform="translate(0,{lift:.1f})">'
        f'<text x="{cx}" y="152" text-anchor="middle" font-size="10.5"'
        f' letter-spacing="1.8" fill="{C["dim"]}" opacity="{st(0):.3f}">'
        f'ONE LINE TO INSTALL, ONE LINE TO ARM IT</text>'
        f'<text x="{cx}" y="204" text-anchor="middle" font-size="26" font-weight="800"'
        f' letter-spacing="0.4" fill="{C["text"]}" opacity="{st(3):.3f}">'
        f'Push with confidence.</text>'
        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="10"'
        f' fill="{C["panel"]}" stroke="{C["border"]}" stroke-width="1"'
        f' opacity="{st(8):.3f}"/>'
        f'<g font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<text x="{bx + 22}" y="{by + 34}" fill="{C["accent"]}" font-weight="700"'
        f' opacity="{st(11):.3f}">$</text>'
        f'<text x="{bx + 40}" y="{by + 34}" fill="{C["text"]}"'
        f' opacity="{st(11):.3f}">cargo install clearedforpush</text>'
        f'<text x="{bx + 22}" y="{by + 66}" fill="{C["accent"]}" font-weight="700"'
        f' opacity="{st(16):.3f}">$</text>'
        f'<text x="{bx + 40}" y="{by + 66}" fill="{C["text"]}"'
        f' opacity="{st(16):.3f}">clearedforpush install-hook</text>'
        f'<text x="{bx + 40 + 28 * CW}" y="{by + 66}" fill="{C["dim"]}"'
        f' opacity="{st(19):.3f}">  # checked on every push</text>'
        f'</g>'
        f'<text x="{cx}" y="396" text-anchor="middle" font-size="11.5"'
        f' font-family="{MONO}" fill="{C["dim"]}" opacity="{st(22):.3f}">'
        f'{GITHUB}  github.com/sanjayrohith/clearedforpush</text>'
        f'<text x="{cx}" y="430" text-anchor="middle" font-size="12.5"'
        f' font-weight="600" fill="{C["accent"]}" opacity="{st(26):.3f}">'
        f'Clear skies and clean merges.</text>'
        f'</g>'
    )


def frame_svg(f, C):
    body = background(C, f)
    body += scene_title(C, f)
    body += scene_terminal(C, f)
    body += scene_outro(C, f)
    show_head = f >= TL["T_TERM"] - 4
    head_a = clamp(ease_out((f - TL["T_TERM"] + 4) / 10.0))
    if f > TL["T_TERM_END"]:
        head_a = clamp(1 - (f - TL["T_TERM_END"]) / 8.0)
    if show_head:
        body += wordmark(C, f, head_a) + caption(C, f)
    body += progress(C, f)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W * SCALE}"'
        f' height="{H * SCALE}" viewBox="0 0 {W} {H}"'
        f' font-family="{MONO}">{defs(C)}{body}</svg>'
    )


# -------------------------------------------------------------------- build --


def render(theme, outdir, workdir, still=None):
    C = DARK if theme == "dark" else LIGHT
    fdir = os.path.join(workdir, theme)
    os.makedirs(fdir, exist_ok=True)

    if still is not None:
        p = os.path.join(workdir, f"still-{theme}-{still}")
        BUF1.scroll = BUF2.scroll = 0.0
        svg = ""
        for f in range(still + 1):          # scroll state is sequential
            svg = frame_svg(f, C)
        open(p + ".svg", "w").write(svg)
        subprocess.run(["rsvg-convert", "-w", str(W * SCALE), "-h", str(H * SCALE),
                        p + ".svg", "-o", p + ".png"], check=True)
        print(p + ".png")
        return

    BUF1.scroll = BUF2.scroll = 0.0
    svgs = []
    for f in range(TOTAL):
        path = os.path.join(fdir, f"{f:04d}.svg")
        with open(path, "w") as fh:
            fh.write(frame_svg(f, C))
        svgs.append(path)

    def raster(path):
        subprocess.run(["rsvg-convert", "-w", str(W * SCALE), "-h", str(H * SCALE),
                        path, "-o", path[:-4] + ".png"], check=True)

    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
        list(ex.map(raster, svgs))

    out = os.path.join(outdir, f"demo-{theme}.gif")
    pal = os.path.join(fdir, "pal.png")
    vf = f"scale={W}:{H}:flags=lanczos"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
                    "-i", os.path.join(fdir, "%04d.png"),
                    "-vf", f"{vf},palettegen=max_colors=128:stats_mode=diff",
                    pal], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
                    "-i", os.path.join(fdir, "%04d.png"), "-i", pal,
                    "-lavfi", f"{vf}[x];[x][1:v]paletteuse=dither=none:"
                              f"diff_mode=rectangle",
                    "-loop", "0", out], check=True)
    size = os.path.getsize(out) / 1e6
    print(f"{out}  {TOTAL} frames  {TOTAL / FPS:.1f}s  {size:.2f} MB")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", choices=["dark", "light", "both"], default="both")
    ap.add_argument("--still", type=int, default=None)
    ap.add_argument("--outdir", default="assets")
    ap.add_argument("--workdir", default=None)
    a = ap.parse_args()

    for tool in ("rsvg-convert", "ffmpeg"):
        if not shutil.which(tool):
            sys.exit(f"missing required tool: {tool}")

    work = a.workdir or os.path.join(os.environ.get("TMPDIR", "/tmp"), "cfp-demo")
    os.makedirs(work, exist_ok=True)
    os.makedirs(a.outdir, exist_ok=True)
    themes = ["dark", "light"] if a.theme == "both" else [a.theme]
    for th in themes:
        render(th, a.outdir, work, a.still)


if __name__ == "__main__":
    main()
