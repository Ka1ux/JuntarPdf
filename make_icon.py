"""Gera icone.ico (documento azul com 'PDF') — rode uma vez: python make_icon.py."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BLUE = (18, 70, 122)
ACCENT = (31, 157, 87)
WHITE = (255, 255, 255)


def _draw(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size
    # Folha de documento com canto dobrado.
    margin = int(s * 0.14)
    fold = int(s * 0.26)
    left, top, right, bottom = margin, margin, s - margin, s - margin
    d.rounded_rectangle([left, top, right, bottom], radius=int(s * 0.08), fill=BLUE)
    # Canto dobrado (triângulo mais claro).
    d.polygon(
        [(right - fold, top), (right, top + fold), (right - fold, top + fold)],
        fill=(70, 120, 170),
    )
    # Faixa "PDF".
    band_h = int(s * 0.26)
    by = int(s * 0.52)
    d.rounded_rectangle(
        [left + int(s * 0.06), by, right - int(s * 0.06), by + band_h],
        radius=int(s * 0.03),
        fill=ACCENT,
    )
    try:
        font = ImageFont.truetype("arialbd.ttf", int(s * 0.17))
    except Exception:
        font = ImageFont.load_default()
    text = "PDF"
    tb = d.textbbox((0, 0), text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    d.text(
        ((s - tw) / 2 - tb[0], by + (band_h - th) / 2 - tb[1]),
        text,
        font=font,
        fill=WHITE,
    )
    return img


def main() -> None:
    sizes = [16, 24, 32, 48, 64, 128, 256]
    base = _draw(256)
    icons = [base.resize((n, n), Image.LANCZOS) for n in sizes]
    out = Path(__file__).with_name("icone.ico")
    icons[0].save(out, format="ICO", sizes=[(n, n) for n in sizes], append_images=icons[1:])
    # PNG grande também, útil para outros usos.
    base.save(Path(__file__).with_name("icone.png"))
    print("Gerado:", out)


if __name__ == "__main__":
    main()
