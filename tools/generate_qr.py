#!/usr/bin/env python3
"""Printable A4 QR sign sheet & individual card generator for AI-Rover LEGO WeDo 2.0.

Generates inside qr_cards/:
  - QR_SHEET_A4_MAIN.png  — ready-to-print A4 sheet (300 DPI) with the 4 core signs:
                            FORWARD, LEFT, RIGHT, STOP
  - QR_SHEET_A4_BONUS.png — bonus A4 sheet with TURBO and BASE_A signs
  - qr_<COMMAND>.png      — individual high-resolution PNG sign cards

Usage:
  python tools/generate_qr.py
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import qrcode
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_ROOT / "qr_cards"

# (QR payload, bold title, subtitle, accent border RGB color)
MAIN_CARDS: List[Tuple[str, str, str, Tuple[int, int, int]]] = [
    ("FORWARD", "FORWARD", "DRIVE STRAIGHT", (0, 150, 90)),
    ("LEFT", "LEFT", "TURN LEFT", (0, 120, 210)),
    ("RIGHT", "RIGHT", "TURN RIGHT", (130, 80, 210)),
    ("STOP", "STOP", "FULL STOP", (215, 45, 45)),
]

BONUS_CARDS: List[Tuple[str, str, str, Tuple[int, int, int]]] = [
    ("TURBO", "TURBO", "TURBO BOOST", (230, 130, 0)),
    ("BASE_A", "BASE_A", "BASE A / FINISH", (0, 160, 175)),
]


def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def build_card(
    qr_payload: str,
    title: str,
    subtitle: str,
    accent: Tuple[int, int, int],
    card_w: int = 1080,
    card_h: int = 1480,
) -> Image.Image:
    """Render a single printable sign card with high error-correction (ECC Level H)."""
    card = Image.new("RGB", (card_w, card_h), (255, 255, 255))
    draw = ImageDraw.Draw(card)

    # Colored sign border
    draw.rectangle([16, 16, card_w - 16, card_h - 16], outline=accent, width=18)

    # Generate high-resilience QR code (ERROR_CORRECT_H handles glare and camera angles)
    qr = qrcode.QRCode(
        version=2,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=24,
        border=4,
    )
    qr.add_data(qr_payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    qr_target = card_w - 180
    qr_img = qr_img.resize((qr_target, qr_target), Image.Resampling.NEAREST)
    card.paste(qr_img, ((card_w - qr_target) // 2, 90))

    # Sign captions below the QR code
    font_title = load_font(105, bold=True)
    font_sub = load_font(58, bold=False)

    tb = draw.textbbox((0, 0), title, font=font_title)
    tw = tb[2] - tb[0]
    draw.text(((card_w - tw) // 2, qr_target + 125), title, fill=accent, font=font_title)

    sb = draw.textbbox((0, 0), subtitle, font=font_sub)
    sw = sb[2] - sb[0]
    draw.text(((card_w - sw) // 2, qr_target + 265), subtitle, fill=(45, 50, 58), font=font_sub)

    return card


def build_a4_sheet(
    cards_spec: List[Tuple[str, str, str, Tuple[int, int, int]]],
    sheet_title: str,
    out_path: Path,
) -> None:
    """Arrange up to 4 cards onto an A4 sheet (2480x3508 px at 300 DPI)."""
    a4_w, a4_h = 2480, 3508
    sheet = Image.new("RGB", (a4_w, a4_h), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)

    header_font = load_font(56, bold=True)
    hb = draw.textbbox((0, 0), sheet_title, font=header_font)
    draw.text(((a4_w - (hb[2] - hb[0])) // 2, 70), sheet_title, fill=(30, 35, 42), font=header_font)

    positions = [
        (110, 210),
        (1290, 210),
        (110, 1820),
        (1290, 1820),
    ]

    for idx, (payload, title, sub, accent) in enumerate(cards_spec[:4]):
        card = build_card(payload, title, sub, accent, card_w=1080, card_h=1520)
        # Also save each card individually
        card.save(OUT_DIR / f"qr_{payload}.png")
        sheet.paste(card, positions[idx])

    sheet.save(out_path, dpi=(300, 300))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    main_sheet = OUT_DIR / "QR_SHEET_A4_MAIN.png"
    bonus_sheet = OUT_DIR / "QR_SHEET_A4_BONUS.png"

    build_a4_sheet(MAIN_CARDS, "AI-ROVER LEGO WeDo 2.0 — ROAD QR SIGNS (A4)", main_sheet)
    build_a4_sheet(BONUS_CARDS, "AI-ROVER LEGO WeDo 2.0 — BONUS QR SIGNS (A4)", bonus_sheet)

    print("QR sign cards generated successfully:")
    print(f"  A4 sheet (4 core signs):     {main_sheet}")
    print(f"  A4 sheet (TURBO + BASE_A):   {bonus_sheet}")
    print(f"  Individual PNG sign cards:   {OUT_DIR}/qr_*.png")


if __name__ == "__main__":
    main()
