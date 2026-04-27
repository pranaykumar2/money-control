"""
renderer/card.py  —  v7 (MoneyControl API)

Changes from v6
----------------
- Migrated from ET Screener API to MoneyControl Rapid Results API
- Data extraction rewritten for new array-based response format
- Table now shows 3 metrics: Revenue, Gross Profit, Net Profit
- Info bar shows LTP, Change%, and Declared Date (PE/EPS/MarketCap removed)
- Header shows LTP + Change badge instead of Market Cap
- Quarter labels sourced from API's tableHeader field
- Sector extracted from seoString path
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
FS_LTP_VAL    = 80    # LTP value in header         (Inter Black)
FS_LTP_LBL    = 39    # "LTP" label                 (Inter Medium)
FS_SECTION    = 56    # hero card labels REVENUE…   (Inter Bold)
FS_META       = 30    # badge / quarter text        (Inter Medium)
FS_SECTOR     = 36    # sector pill                 (Inter SemiBold)
FS_BADGE      = 72    # growth badges               (Inter SemiBold)

FS_TBL_HDR    = 54    # row headers  METRIC / CURRENT QTR …   (Inter Black)
FS_TBL_LBL    = 54    # col labels   Revenue / Net Profit      (Inter Black)
FS_TBL_VAL    = 54    # data values                            (Inter Regular)
FS_INFO_LBL   = 44    # LTP / CHANGE / DECLARED               (Inter Black)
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
C_TEXT_300     = "#94A3B8"   # muted (LTP label)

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


def _parse_mc_value(val_str):
    """
    Parse a MoneyControl value string like '87,183' or '0.00' or '--' into
    a display string suitable for the card. Returns the raw string for display
    (with ₹ and Cr suffix) and the numeric value for growth colouring.
    """
    if val_str is None or str(val_str).strip() in ("", "--", "NA", "N/A"):
        return "N/A", None
    s = str(val_str).strip().replace(",", "")
    try:
        v = float(s)
        sym = "\u20b9"
        if abs(v) >= 100_000:
            return f"{sym}{v / 100_000:.2f}L Cr", v
        if abs(v) >= 1:
            # Re-display with commas for readability
            return f"{sym}{v:,.2f} Cr", v
        return f"{sym}{v:.2f} Cr", v
    except (ValueError, TypeError):
        return str(val_str), None


def _fmt_growth(val):
    """Format a growth percentage for display with colour coding."""
    if val is None or str(val).strip() in ("", "--", "NA", "N/A"):
        return "N/A", C_NEUTRAL_BG, C_NEUTRAL_TXT
    try:
        v = float(str(val).replace(",", ""))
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
        "ltp_val":    _font(INTER_BLACK,    FS_LTP_VAL),
        "ltp_lbl":    _font(INTER_MEDIUM,   FS_LTP_LBL),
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

    # ── Data extraction (MoneyControl API format) ─────────────────────────
    stock_name    = str(data.get("stockName",     "Unknown Company"))
    sector        = str(data.get("sectorName",    ""))
    financial_type = str(data.get("financialType", ""))
    exchange      = str(data.get("exchange",      ""))
    ltp           = str(data.get("ltp",           ""))
    change_p      = data.get("changeP",           "")
    seo_string    = str(data.get("seoString",     ""))

    # Table header from API: ["Q4 FY25-26", "Mar 26", "Mar 25", "Growth"]
    table_header  = data.get("tableHeader", [])
    qtr_label     = table_header[0] if len(table_header) > 0 else "N/A"
    cur_qtr_lbl   = table_header[1] if len(table_header) > 1 else "Current"
    prev_qtr_lbl  = table_header[2] if len(table_header) > 2 else "Prev Year"

    # Quarter data: [["Revenue","87,183","86,779","0.47"], ["Gross Profit",...], ["Net Profit",...]]
    quarter_data  = data.get("quarterData", [])

    # Extract metrics from quarterData arrays
    def _get_metric(idx):
        """Get (label, current, previous, growth) from quarterData[idx]."""
        if idx < len(quarter_data) and len(quarter_data[idx]) >= 4:
            row = quarter_data[idx]
            return row[0], row[1], row[2], row[3]
        return "N/A", "N/A", "N/A", "N/A"

    rev_label,  rev_cur,  rev_prev,  rev_growth  = _get_metric(0)
    gp_label,   gp_cur,   gp_prev,   gp_growth   = _get_metric(1)
    np_label,   np_cur,   np_prev,   np_growth    = _get_metric(2)

    # Format values for hero cards
    rev_display,  _ = _parse_mc_value(rev_cur)
    np_display,   _ = _parse_mc_value(np_cur)

    # LTP formatting
    ltp_str = f"\u20b9{ltp}" if ltp else "N/A"

    # Change % formatting
    change_str = ""
    change_bg  = C_NEUTRAL_BG
    change_fg  = C_NEUTRAL_TXT
    try:
        cp = float(str(change_p).replace(",", ""))
        if cp > 0:
            change_str = f"+{cp:.2f}%"
            change_bg  = C_GREEN_BG
            change_fg  = C_GREEN_TXT
        elif cp < 0:
            change_str = f"{cp:.2f}%"
            change_bg  = C_RED_BG
            change_fg  = C_RED_TXT
        else:
            change_str = "0.00%"
    except (ValueError, TypeError):
        change_str = str(change_p) if change_p else "N/A"

    # Declared date — parse "April 18, 2026" to "18 Apr 2026"
    declared_raw = str(data.get("declaredDate", ""))
    declared_str = "N/A"
    if declared_raw:
        try:
            dt = datetime.strptime(declared_raw, "%B %d, %Y")
            declared_str = dt.strftime("%d %b %Y")
        except (ValueError, TypeError):
            declared_str = declared_raw  # Use as-is if parsing fails

    # Exchange display
    exchange_display = "NSE" if exchange == "N" else "BSE" if exchange == "B" else exchange

    # ── Layout geometry  (expanded height for 3 table rows) ───────────────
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
    TBL_H     = HDR_H + ROW_H * 3 + 30   # 3 rows now (Revenue, Gross Profit, Net Profit)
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

    qtr_str  = qtr_label + (f"  ·  {financial_type}" if financial_type else "")
    badge_cy = ACCENT_H + TOP_PAD + STATUS_H // 2
    draw.text((MARGIN + bw + 30, badge_cy - FS_META // 2),
              qtr_str, font=fonts["meta"], fill=C_TEXT_500)

    # LTP + Change — right-aligned, vertically centred on company name row
    ltp_lbl_w  = _tw(draw, "LTP", fonts["ltp_lbl"])
    ltp_val_w  = _tw(draw, ltp_str, fonts["ltp_val"])
    ltp_blk_w  = max(ltp_lbl_w, ltp_val_w)

    # If we have a change badge, account for its width
    change_badge_w = 0
    if change_str:
        change_badge_w = _tw(draw, change_str, fonts["ltp_lbl"]) + 40  # badge padding

    total_rhs_w = ltp_blk_w + (24 + change_badge_w if change_str else 0)
    ltp_blk_x   = W - MARGIN - total_rhs_w
    ltp_blk_h   = FS_LTP_LBL + 9 + FS_LTP_VAL
    ltp_blk_y   = NAME_Y + (FS_COMPANY - ltp_blk_h) // 2

    draw.text((ltp_blk_x, ltp_blk_y),
              "LTP", font=fonts["ltp_lbl"], fill=C_TEXT_500)
    draw.text((ltp_blk_x, ltp_blk_y + FS_LTP_LBL + 9),
              ltp_str, font=fonts["ltp_val"], fill=C_BLACK)

    # Change badge next to LTP value
    if change_str:
        chg_badge_x = ltp_blk_x + ltp_val_w + 24
        chg_badge_y = ltp_blk_y + FS_LTP_LBL + 9 + (FS_LTP_VAL - FS_LTP_LBL) // 2
        _badge(draw, chg_badge_x, chg_badge_y, change_str, change_bg, change_fg,
               fonts["ltp_lbl"], pad_h=18, pad_v=8, radius=10)

    # Company name
    max_name_w = ltp_blk_x - MARGIN - 48
    name = stock_name
    cf   = fonts["company"]
    while len(name) > 4 and _tw(draw, name, cf) > max_name_w:
        name = name[:-1]
    if name != stock_name:
        name = name.rstrip() + "\u2026"
    draw.text((MARGIN, NAME_Y), name, font=cf, fill=C_BLACK)

    # Sector pill + Exchange badge
    badge_x = MARGIN
    if sector:
        sw = _badge(draw, badge_x, SECTOR_Y, sector, C_SECTOR_BG, C_SECTOR_TXT,
               fonts["sector"], pad_h=30, pad_v=17, radius=36)
        badge_x += sw + 18

    if exchange_display:
        ex_bg = "#DBEAFE" if exchange_display == "NSE" else "#FEF3C7"
        ex_fg = "#1D4ED8" if exchange_display == "NSE" else "#B45309"
        _badge(draw, badge_x, SECTOR_Y, exchange_display, ex_bg, ex_fg,
               fonts["sector"], pad_h=24, pad_v=17, radius=36)

    # ═══════════════════════════════════════════════════════════════════════
    # ZONE 2 — HERO CARDS
    # ═══════════════════════════════════════════════════════════════════════
    card_w  = (W - MARGIN*2 - 24) // 2
    hero_xs = [MARGIN, MARGIN + card_w + 24]

    _hero_card(draw, hero_xs[0], HERO_TOP, card_w, HERO_H,
               C_REV_BG,  C_REV_BD,  "REVENUE",    rev_display,  rev_growth,  fonts)
    _hero_card(draw, hero_xs[1], HERO_TOP, card_w, HERO_H,
               C_PROF_BG, C_PROF_BD, "NET PROFIT",  np_display,  np_growth, fonts)

    # ═══════════════════════════════════════════════════════════════════════
    # ZONE 3 — COMPARISON TABLE (3 rows, all cells center-aligned)
    # ═══════════════════════════════════════════════════════════════════════
    TBL_W = W - MARGIN*2

    draw.rounded_rectangle(
        [MARGIN, TBL_TOP, MARGIN+TBL_W, TBL_BOT],
        radius=21, fill=C_CARD_BG, outline=C_CARD_BORDER, width=2)

    # Column boundaries — store (left_x, width) pairs for centering
    c_props = [
        (MARGIN,                         int(TBL_W*0.20)),
        (MARGIN + int(TBL_W*0.20),       int(TBL_W*0.25)),
        (MARGIN + int(TBL_W*0.45),       int(TBL_W*0.25)),
        (MARGIN + int(TBL_W*0.70),       TBL_W - int(TBL_W*0.70)),
    ]

    # Header row tint
    draw.rounded_rectangle(
        [MARGIN+9, TBL_TOP+9, MARGIN+TBL_W-9, TBL_TOP+HDR_H],
        radius=15, fill=C_TBL_HDR_BG)

    # Row headers — Inter Black, true black, centered in each column
    hdr_texts = ["METRIC", cur_qtr_lbl.upper(), prev_qtr_lbl.upper(), "GROWTH"]
    hdr_y = TBL_TOP + (HDR_H - FS_TBL_HDR) // 2

    for (cx, cw), hdr in zip(c_props, hdr_texts):
        _draw_centered(draw, hdr, fonts["tbl_hdr"], cx, cw, hdr_y, C_BLACK)

    # Vertical separators
    for (cx, _) in c_props[1:]:
        draw.line([(cx-1, TBL_TOP+12), (cx-1, TBL_BOT-12)], fill=C_TBL_SEP, width=1)

    # Data rows — 3 metrics now
    rows = [
        (rev_label or "Revenue",      rev_cur,  rev_prev,  rev_growth),
        (gp_label  or "Gross Profit", gp_cur,   gp_prev,   gp_growth),
        (np_label  or "Net Profit",   np_cur,   np_prev,   np_growth),
    ]
    for i, (lbl, cur, prev, growth) in enumerate(rows):
        ry = TBL_TOP + HDR_H + i*ROW_H
        cell_y = ry + (ROW_H - FS_TBL_LBL) // 2

        if i > 0:
            draw.line([(MARGIN+18, ry), (MARGIN+TBL_W-18, ry)], fill=C_RULE, width=1)

        # Col label (Revenue / Gross Profit / Net Profit) — Inter Black, black, centered
        _draw_centered(draw, lbl, fonts["tbl_lbl"], c_props[0][0], c_props[0][1],
                       cell_y, C_BLACK)

        # Current & Previous values — displayed as raw strings with ₹ prefix
        cur_display = f"\u20b9{cur}" if cur and str(cur).strip() not in ("--", "N/A", "") else "N/A"
        prev_display = f"\u20b9{prev}" if prev and str(prev).strip() not in ("--", "N/A", "") else "N/A"

        # Growth — colour coded
        growth_str = str(growth).strip() if growth else ""
        if growth_str and growth_str not in ("--", "N/A", ""):
            try:
                gv = float(growth_str.replace(",", ""))
                if gv > 0:
                    growth_display = f"+{growth_str}%"
                    g_color = C_GREEN_TXT
                elif gv < 0:
                    growth_display = f"{growth_str}%"
                    g_color = C_RED_TXT
                else:
                    growth_display = f"{growth_str}%"
                    g_color = C_NEUTRAL_TXT
            except ValueError:
                growth_display = growth_str
                g_color = C_NEUTRAL_TXT
        else:
            growth_display = "--"
            g_color = C_NEUTRAL_TXT

        _draw_centered(draw, cur_display, fonts["tbl_val"], c_props[1][0], c_props[1][1], cell_y, C_BLACK)
        _draw_centered(draw, prev_display, fonts["tbl_val"], c_props[2][0], c_props[2][1], cell_y, C_TEXT_500)
        _draw_centered(draw, growth_display, fonts["tbl_val"], c_props[3][0], c_props[3][1], cell_y, g_color)

    # ═══════════════════════════════════════════════════════════════════════
    # ZONE 4 — INFO BAR (LTP · Change% · Declared)
    # Labels: Inter Black, larger, true black
    # Values: Inter Regular, normal weight
    # Both centred within each segment
    # ═══════════════════════════════════════════════════════════════════════
    draw.rounded_rectangle(
        [MARGIN, INFO_TOP, MARGIN+TBL_W, INFO_BOT],
        radius=18, fill=C_CARD_BG, outline=C_CARD_BORDER, width=2)

    seg_w = TBL_W // 3

    for i, (lbl, val) in enumerate([
        ("LTP",       ltp_str),
        ("CHANGE",    change_str or "N/A"),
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
        # Use colour coding for CHANGE value
        val_color = C_BLACK
        if lbl == "CHANGE":
            val_color = change_fg

        vw = _tw(draw, val, fonts["info_val"])
        draw.text((seg_x + (seg_w - vw) // 2, ty + FS_INFO_LBL + 28),
                  val, font=fonts["info_val"], fill=val_color)

        if i > 0:
            draw.line([(seg_x, INFO_TOP+21), (seg_x, INFO_BOT-21)],
                      fill=C_TBL_SEP, width=1)

    img.save(output_path, "JPEG", quality=95, optimize=True)
    return output_path