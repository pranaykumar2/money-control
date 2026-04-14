"""
renderer/card.py  —  v6

Changes from v5
---------------
- Market Cap value enlarged to match hero card values (FS_HERO_VAL)
- Table row headers (METRIC / CURRENT QTR / …) : Inter Black, true black
- Table col labels (Revenue / Net Profit)       : same size + weight as row headers
- Table data values                             : Inter Regular, normal weight
- All table cells center-aligned
- Info bar labels (PE RATIO / EPS / DECLARED)  : larger, Inter Black, true black
- Info bar values                               : Inter Regular, normal weight
"""

import os
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageDraw, ImageFont

os.makedirs("assets", exist_ok=True)
os.makedirs("cache",  exist_ok=True)

# ── Inter font resolver ───────────────────────────────────────────────────────
def _inter(weight, pt="28"):
    for p in (f"assets/Inter_{pt}pt-{weight}.ttf",
              f"assets/Inter_24pt-{weight}.ttf",
              f"assets/Inter_18pt-{weight}.ttf"):
        if os.path.exists(p):
            return p
    return f"assets/Inter_{pt}pt-{weight}.ttf"   # Pillow will raise cleanly

INTER_BLACK    = _inter("Black")
INTER_BOLD     = _inter("Bold")
INTER_SEMIBOLD = _inter("SemiBold")
INTER_MEDIUM   = _inter("Medium")
INTER_REGULAR  = _inter("Regular")

# ── Canvas ────────────────────────────────────────────────────────────────────
W      = 2400       # 1.5× from 1600 — readable on Telegram without zooming
MARGIN = 108        # 1.5× from 72

# ── Type scale  (all values 1.5× from v6 base) ───────────────────────────────
FS_COMPANY    = 96    # company name                (Inter Black)
FS_HERO_VAL   = 135   # Revenue / Net Profit value  (Inter Black)
FS_MCAP_VAL   = 80    # Market Cap value in header  (Inter Black)
FS_MCAP_LBL   = 39    # "MARKET CAP" label          (Inter Medium)
FS_SECTION    = 56    # hero card labels REVENUE…   (Inter Bold)
FS_META       = 30    # badge / quarter text        (Inter Medium)
FS_SECTOR     = 36    # sector pill                 (Inter SemiBold) ← bigger
FS_BADGE      = 72    # growth badges               (Inter SemiBold)

FS_TBL_HDR    = 54    # row headers  METRIC / CURRENT QTR …   (Inter Black)
FS_TBL_LBL    = 54    # col labels   Revenue / Net Profit      (Inter Black)
FS_TBL_VAL    = 54    # data values                            (Inter Regular)
FS_INFO_LBL   = 44    # PE RATIO / EPS / DECLARED              (Inter Black)
FS_INFO_VAL   = 60    # info bar values                        (Inter Regular)

# ── Palette ───────────────────────────────────────────────────────────────────
C_BASE         = "#F1F5F9"
C_CARD_BG      = "#FFFFFF"
C_CARD_BORDER  = "#E2E8F0"
C_ACCENT_L     = "#0F172A"
C_ACCENT_R     = "#4338CA"

C_BLACK        = "#0F172A"   # true black — headers, labels that must pop
C_TEXT_700     = "#1E293B"   # current-qtr values
C_TEXT_500     = "#475569"   # comparison values, meta
C_TEXT_300     = "#94A3B8"   # muted (market cap label)

C_RULE         = "#E2E8F0"
C_TBL_HDR_BG   = "#F8FAFC"
C_TBL_SEP      = "#CBD5E1"

C_REV_BG       = "#F0FDF4";  C_REV_BD  = "#86EFAC"
C_PROF_BG      = "#EFF6FF";  C_PROF_BD = "#93C5FD"

C_GREEN_BG     = "#DCFCE7";  C_GREEN_TXT = "#15803D"
C_RED_BG       = "#FEE2E2";  C_RED_TXT   = "#DC2626"
C_NEUTRAL_BG   = "#F1F5F9";  C_NEUTRAL_TXT="#475569"

C_SECTOR_BG    = "#EEF2FF";  C_SECTOR_TXT = "#4338CA"
C_NEW_BG       = "#DCFCE7";  C_NEW_TXT    = "#15803D"
C_UPD_BG       = "#FEF3C7";  C_UPD_TXT    = "#B45309"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def _tw(draw, text, font):
    try:
        return int(draw.textlength(text, font=font))
    except AttributeError:
        return draw.textsize(text, font=font)[0]


# Quarter-month mapping for computing the previous sequential quarter (QoQ)
_QTR_PREV = {
    "jan": ("Oct", -1), "feb": ("Nov", -1), "mar": ("Dec", -1),
    "apr": ("Jan",  0), "may": ("Feb",  0), "jun": ("Mar",  0),
    "jul": ("Apr",  0), "aug": ("May",  0), "sep": ("Jun",  0),
    "oct": ("Jul",  0), "nov": ("Aug",  0), "dec": ("Sep",  0),
}

def _prev_qtr_name(active_qtr_name: str) -> str:
    """
    Compute the previous sequential quarter name from the API's activeQuarterName.
    E.g.  "Mar 26" → "Dec 25",  "Jun 26" → "Mar 26",  "Dec 26" → "Sep 26"
    """
    parts = active_qtr_name.strip().split()
    if len(parts) != 2:
        return "Prev Qtr"
    month_str, year_str = parts[0], parts[1]
    lookup = _QTR_PREV.get(month_str.lower())
    if not lookup:
        return "Prev Qtr"
    prev_month, year_delta = lookup
    try:
        prev_year = int(year_str) + year_delta
        return f"{prev_month} {prev_year:02d}"
    except ValueError:
        return "Prev Qtr"


def _fmt_crore(val):
    if val is None or val in ("", "NA", "N/A"):
        return "N/A"
    try:
        v = float(val)
        sym = "\u20b9"
        if v >= 100_000:
            return f"{sym}{v / 100_000:.2f}L Cr"
        return f"{sym}{v:,.2f} Cr"
    except Exception:
        return str(val)


def _fmt_growth(val):
    if val is None or val in ("", "NA", "N/A"):
        return "N/A", C_NEUTRAL_BG, C_NEUTRAL_TXT
    try:
        v = float(val)
        if v > 0:
            return f"+{v:.2f}% (YOY)", C_GREEN_BG, C_GREEN_TXT
        if v < 0:
            return f"{v:.2f}% (YOY)", C_RED_BG, C_RED_TXT
        return "0.00% (YOY)", C_NEUTRAL_BG, C_NEUTRAL_TXT
    except Exception:
        return str(val), C_NEUTRAL_BG, C_NEUTRAL_TXT


def _badge(draw, x, y, text, bg, fg, font, pad_h=16, pad_v=9, radius=8):
    w = _tw(draw, text, font) + pad_h * 2
    h = font.size + pad_v * 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=bg)
    draw.text((x + pad_h, y + pad_v), text, font=font, fill=fg)
    return w


def _gradient_bar(draw, x1, y1, x2, y2, hex_l, hex_r, steps=200):
    rl,gl,bl = int(hex_l[1:3],16),int(hex_l[3:5],16),int(hex_l[5:7],16)
    rr,gr,br = int(hex_r[1:3],16),int(hex_r[3:5],16),int(hex_r[5:7],16)
    bw = x2-x1
    for i in range(steps):
        t=i/steps
        r=int(rl+(rr-rl)*t); g=int(gl+(gr-gl)*t); b=int(bl+(br-bl)*t)
        sx=x1+int(bw*i/steps); ex=x1+int(bw*(i+1)/steps)
        draw.rectangle([sx,y1,ex,y2], fill=f"#{r:02x}{g:02x}{b:02x}")


def _draw_centered(draw, text, font, col_x, col_w, y, color):
    """Draw text horizontally centered within a column."""
    tw = _tw(draw, text, font)
    x  = col_x + (col_w - tw) // 2
    draw.text((x, y), text, font=font, fill=color)


def _hero_card(draw, x, y, w, h, bg, border, label, value, growth_val, fonts):
    draw.rounded_rectangle([x, y, x+w, y+h], radius=24, fill=bg,
                           outline=border, width=3)
    PAD = 76
    draw.text((x+PAD, y+PAD), label, font=fonts["section"], fill=C_TEXT_500)

    vy = y + PAD + fonts["section"].size + 32
    vf = fonts["hero_val"]
    display = value
    while len(display) > 3 and _tw(draw, display, vf) > w - PAD*2:
        display = display[:-1]
    if display != value:
        display = display.rstrip() + "\u2026"
    draw.text((x+PAD, vy), display, font=vf, fill=C_BLACK)

    gr_lbl, gr_bg, gr_fg = _fmt_growth(growth_val)
    _badge(draw, x+PAD, vy+vf.size+48, gr_lbl, gr_bg, gr_fg,
           fonts["badge"], pad_h=30, pad_v=18, radius=16)


# ── Main renderer ─────────────────────────────────────────────────────────────

def generate_result_card(data, is_update=False, output_path="cache/result_card.jpg"):

    fonts = {
        "company":    _font(INTER_BLACK,    FS_COMPANY),
        "hero_val":   _font(INTER_BLACK,    FS_HERO_VAL),
        "mcap_val":   _font(INTER_BLACK,    FS_MCAP_VAL),   # ← Inter Black, same size as hero
        "mcap_lbl":   _font(INTER_MEDIUM,   FS_MCAP_LBL),
        "section":    _font(INTER_BOLD,     FS_SECTION),
        "meta":       _font(INTER_MEDIUM,   FS_META),
        "sector":     _font(INTER_SEMIBOLD, FS_SECTOR),
        "badge":      _font(INTER_SEMIBOLD, FS_BADGE),
        # Table — header row and col labels share one font (Black, same size)
        "tbl_hdr":    _font(INTER_BLACK,    FS_TBL_HDR),    # row headers (METRIC, CURRENT QTR…)
        "tbl_lbl":    _font(INTER_BLACK,    FS_TBL_LBL),    # col labels  (Revenue, Net Profit)
        # Table data — Regular weight, same size as headers for visual rhythm
        "tbl_val":    _font(INTER_REGULAR,  FS_TBL_VAL),
        # Info bar — label Black+big, value Regular+normal
        "info_lbl":   _font(INTER_BLACK,    FS_INFO_LBL),
        "info_val":   _font(INTER_REGULAR,  FS_INFO_VAL),
    }

    # ── Data extraction ───────────────────────────────────────────────────
    asset_name  = str(data.get("assetName",           "Unknown Company"))
    sector      = str(data.get("sectorName",          ""))
    result_type = str(data.get("resultType",          ""))
    qtr         = str(data.get("quarterName",         "N/A"))

    # Quarter labels for table headers (keep faithful to API values)
    active_qtr_lbl = str(data.get("activeQuarterName",  "Current"))   # e.g. "Mar 26"
    yoy_qtr_lbl    = str(data.get("previousQuarterName", "Prev Year"))  # e.g. "Mar 25" (same qtr last year)
    qoq_qtr_lbl    = _prev_qtr_name(active_qtr_lbl)                    # e.g. "Dec 25" (prev sequential qtr)

    sales_d = data.get("salesData")     or {}
    np_d    = data.get("netProfitData") or {}

    s_val  = sales_d.get("activeQuarter");  s_gr   = sales_d.get("growth")
    np_val = np_d.get("activeQuarter");     np_gr  = np_d.get("growth")

    # QoQ (previous sequential quarter) — use TOP-LEVEL fields
    # NOTE: salesData.previousQuarter is actually YoY (same quarter last year),
    #       NOT the previous sequential quarter. The true QoQ value is the
    #       top-level salesPreviousQuarter / profitPreviousQuarter field.
    s_prev  = data.get("salesPreviousQuarter")
    np_prev = data.get("profitPreviousQuarter")

    # YoY (same quarter last year)
    s_yoy  = data.get("salesLastYearQuarter")
    np_yoy = data.get("profitLastYearQuarter")
    mc     = data.get("marketCap")
    pe     = data.get("pe")
    eps    = data.get("eps")
    mc_str = _fmt_crore(mc)

    declared_ts  = data.get("declaredDate")
    declared_str = "N/A"
    if declared_ts:
        try:
            _IST = timezone(timedelta(hours=5, minutes=30))
            declared_str = datetime.fromtimestamp(
                declared_ts/1000, tz=_IST).strftime("%d %b %Y")
        except Exception:
            pass

    # ── Layout geometry  (expanded height) ────────────────────────────────
    ACCENT_H = 12
    TOP_PAD  = 55

    STATUS_H  = FS_META + 14*2
    NAME_Y    = ACCENT_H + TOP_PAD + STATUS_H + 40
    SECTOR_Y  = NAME_Y + FS_COMPANY + 35
    SECTOR_H  = FS_SECTOR + 24*2
    ZONE1_BOT = SECTOR_Y + SECTOR_H

    HERO_TOP  = ZONE1_BOT + 60
    HERO_H    = 76 + FS_SECTION + 32 + FS_HERO_VAL + 48 + FS_BADGE + 48 + 76
    HERO_BOT  = HERO_TOP + HERO_H

    TBL_TOP   = HERO_BOT + 50
    ROW_H     = 145
    HDR_H     = 130
    TBL_H     = HDR_H + ROW_H * 2 + 30
    TBL_BOT   = TBL_TOP + TBL_H

    INFO_TOP  = TBL_BOT + 50
    INFO_H    = FS_INFO_LBL + 28 + FS_INFO_VAL + 60*2
    INFO_BOT  = INFO_TOP + INFO_H

    H = INFO_BOT + 60

    img  = Image.new("RGB", (W, H), color=C_BASE)
    draw = ImageDraw.Draw(img)

    _gradient_bar(draw, 0, 0, W, ACCENT_H, C_ACCENT_L, C_ACCENT_R)

    # ═══════════════════════════════════════════════════════════════════════
    # ZONE 1 — HEADER
    # ═══════════════════════════════════════════════════════════════════════

    b_txt = "UPDATED" if is_update else "NEW RESULT"
    b_bg  = C_UPD_BG  if is_update else C_NEW_BG
    b_fg  = C_UPD_TXT if is_update else C_NEW_TXT
    bw = _badge(draw, MARGIN, ACCENT_H + TOP_PAD, b_txt, b_bg, b_fg,
                fonts["meta"], pad_h=27, pad_v=14, radius=12)

    qtr_str  = qtr + (f"  ·  {result_type}" if result_type else "")
    badge_cy = ACCENT_H + TOP_PAD + STATUS_H // 2
    draw.text((MARGIN + bw + 30, badge_cy - FS_META // 2),
              qtr_str, font=fonts["meta"], fill=C_TEXT_500)

    # Market Cap — right-aligned, vertically centred on company name row
    mc_lbl_w  = _tw(draw, "MARKET CAP", fonts["mcap_lbl"])
    mc_val_w  = _tw(draw, mc_str,       fonts["mcap_val"])
    mc_blk_w  = max(mc_lbl_w, mc_val_w)
    mc_blk_x  = W - MARGIN - mc_blk_w
    mc_blk_h  = FS_MCAP_LBL + 9 + FS_MCAP_VAL
    mc_blk_y  = NAME_Y + (FS_COMPANY - mc_blk_h) // 2

    draw.text((mc_blk_x, mc_blk_y),
              "MARKET CAP", font=fonts["mcap_lbl"], fill=C_TEXT_500)
    draw.text((mc_blk_x, mc_blk_y + FS_MCAP_LBL + 9),
              mc_str, font=fonts["mcap_val"], fill=C_BLACK)

    # Company name
    max_name_w = mc_blk_x - MARGIN - 48
    name = asset_name
    cf   = fonts["company"]
    while len(name) > 4 and _tw(draw, name, cf) > max_name_w:
        name = name[:-1]
    if name != asset_name:
        name = name.rstrip() + "\u2026"
    draw.text((MARGIN, NAME_Y), name, font=cf, fill=C_BLACK)

    if sector:
        _badge(draw, MARGIN, SECTOR_Y, sector, C_SECTOR_BG, C_SECTOR_TXT,
               fonts["sector"], pad_h=30, pad_v=17, radius=36)

    # ═══════════════════════════════════════════════════════════════════════
    # ZONE 2 — HERO CARDS
    # ═══════════════════════════════════════════════════════════════════════
    card_w  = (W - MARGIN*2 - 24) // 2
    hero_xs = [MARGIN, MARGIN + card_w + 24]

    _hero_card(draw, hero_xs[0], HERO_TOP, card_w, HERO_H,
               C_REV_BG,  C_REV_BD,  "REVENUE",    _fmt_crore(s_val),  s_gr,  fonts)
    _hero_card(draw, hero_xs[1], HERO_TOP, card_w, HERO_H,
               C_PROF_BG, C_PROF_BD, "NET PROFIT",  _fmt_crore(np_val), np_gr, fonts)

    # ═══════════════════════════════════════════════════════════════════════
    # ZONE 3 — COMPARISON TABLE (all cells center-aligned)
    # ═══════════════════════════════════════════════════════════════════════
    TBL_W = W - MARGIN*2

    draw.rounded_rectangle(
        [MARGIN, TBL_TOP, MARGIN+TBL_W, TBL_BOT],
        radius=21, fill=C_CARD_BG, outline=C_CARD_BORDER, width=2)

    # Column boundaries — store (left_x, width) pairs for centering
    c_props = [
        (MARGIN,                         int(TBL_W*0.17)),
        (MARGIN + int(TBL_W*0.17),       int(TBL_W*0.28)),
        (MARGIN + int(TBL_W*0.45),       int(TBL_W*0.28)),
        (MARGIN + int(TBL_W*0.73),       TBL_W - int(TBL_W*0.73)),
    ]

    # Header row tint
    draw.rounded_rectangle(
        [MARGIN+9, TBL_TOP+9, MARGIN+TBL_W-9, TBL_TOP+HDR_H],
        radius=15, fill=C_TBL_HDR_BG)

    # Row headers — Inter Black, true black, centered in each column
    hdr_texts = ["METRIC", active_qtr_lbl.upper(), f"{qoq_qtr_lbl.upper()} (QOQ)", f"{yoy_qtr_lbl.upper()} (YOY)"]
    hdr_y = TBL_TOP + (HDR_H - FS_TBL_HDR) // 2

    for (cx, cw), hdr in zip(c_props, hdr_texts):
        _draw_centered(draw, hdr, fonts["tbl_hdr"], cx, cw, hdr_y, C_BLACK)

    # Vertical separators
    for (cx, _) in c_props[1:]:
        draw.line([(cx-1, TBL_TOP+12), (cx-1, TBL_BOT-12)], fill=C_TBL_SEP, width=1)

    # Data rows
    rows = [
        ("Revenue",    _fmt_crore(s_val),  _fmt_crore(s_prev), _fmt_crore(s_yoy)),
        ("Net Profit", _fmt_crore(np_val), _fmt_crore(np_prev), _fmt_crore(np_yoy)),
    ]
    for i, (lbl, cur, qoq, yoy) in enumerate(rows):
        ry = TBL_TOP + HDR_H + i*ROW_H
        cell_y = ry + (ROW_H - FS_TBL_LBL) // 2

        if i > 0:
            draw.line([(MARGIN+18, ry), (MARGIN+TBL_W-18, ry)], fill=C_RULE, width=1)

        # Col label (Revenue / Net Profit) — Inter Black, black, centered
        _draw_centered(draw, lbl, fonts["tbl_lbl"], c_props[0][0], c_props[0][1],
                       cell_y, C_BLACK)

        # Data values — Inter Regular, normal weight, centered, all black
        for (cx, cw), val in zip(c_props[1:], [cur, qoq, yoy]):
            _draw_centered(draw, val, fonts["tbl_val"], cx, cw, cell_y, C_BLACK)

    # ═══════════════════════════════════════════════════════════════════════
    # ZONE 4 — INFO BAR (PE · EPS · Declared)
    # Labels: Inter Black, larger, true black
    # Values: Inter Regular, normal weight
    # Both centred within each segment
    # ═══════════════════════════════════════════════════════════════════════
    draw.rounded_rectangle(
        [MARGIN, INFO_TOP, MARGIN+TBL_W, INFO_BOT],
        radius=18, fill=C_CARD_BG, outline=C_CARD_BORDER, width=2)

    seg_w    = TBL_W // 3
    pe_disp  = str(pe)         if pe  not in (None, "", "NA") else "N/A"
    eps_disp = f"\u20b9{eps}"  if eps not in (None, "", "NA") else "N/A"

    for i, (lbl, val) in enumerate([
        ("PE RATIO",  pe_disp),
        ("EPS",       eps_disp),
        ("DECLARED",  declared_str),
    ]):
        seg_x = MARGIN + seg_w * i
        stack_h = FS_INFO_LBL + 28 + FS_INFO_VAL
        ty = INFO_TOP + (INFO_H - stack_h) // 2

        # Label — Inter Black, black, centred
        lw = _tw(draw, lbl, fonts["info_lbl"])
        draw.text((seg_x + (seg_w - lw) // 2, ty),
                  lbl, font=fonts["info_lbl"], fill=C_BLACK)

        # Value — Inter Regular, normal, centred
        vw = _tw(draw, val, fonts["info_val"])
        draw.text((seg_x + (seg_w - vw) // 2, ty + FS_INFO_LBL + 28),
                  val, font=fonts["info_val"], fill=C_BLACK)

        if i > 0:
            draw.line([(seg_x, INFO_TOP+21), (seg_x, INFO_BOT-21)],
                      fill=C_TBL_SEP, width=1)

    img.save(output_path, "JPEG", quality=95, optimize=True)
    return output_path