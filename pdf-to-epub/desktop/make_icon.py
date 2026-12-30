"""Generate the small application icon (run once; requires Pillow)."""
from pathlib import Path
from PIL import Image, ImageDraw


ACCENT = "#b4552e"


def make_icon(out_dir: Path):
    s = 1024
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # warm rounded tile
    d.rounded_rectangle((24, 24, s - 24, s - 24), radius=170, fill="#f5efe3", outline="#d9cdb9", width=12)
    # two open pages
    left = [(180, 270), (460, 300), (460, 740), (260, 690), (180, 600)]
    right = [(844, 270), (564, 300), (564, 740), (764, 690), (844, 600)]
    d.polygon(left, fill="#fffdf8")
    d.polygon(right, fill="#fffdf8")
    # page outlines
    dark = "#18251f"
    for pts in (left, right):
        d.line(pts + [pts[0]], fill=dark, width=26, joint="curve")
    d.line((512, 300, 512, 740), fill=dark, width=18)
    # text lines on the left page
    for y in (405, 490, 575):
        d.line((285, y, 410, y + 16), fill=ACCENT, width=22)
    # small arrow and lines on the right page
    d.line((620, 560, 760, 560), fill=dark, width=22)
    d.line((740, 520, 780, 560, 740, 600), fill=ACCENT, width=22, joint="curve")
    d.line((620, 430, 770, 430), fill=dark, width=18)
    d.line((620, 470, 720, 470), fill=dark, width=18)
    small = im.resize((256, 256), Image.Resampling.LANCZOS)
    out_dir.mkdir(parents=True, exist_ok=True)
    small.save(out_dir / "app_icon.png")
    im.resize((256, 256), Image.Resampling.LANCZOS).save(
        out_dir / "app_icon.ico", format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    )
    print("wrote", out_dir / "app_icon.ico")


if __name__ == "__main__":
    make_icon(Path(__file__).resolve().parent)
