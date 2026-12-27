from pathlib import Path

from PIL import Image, ImageDraw


Box = tuple[int, int, int, int]


def redact(img: Image.Image, boxes: list[Box], dst: Path) -> None:
    """Save a copy of img with the boxes blacked out and no metadata."""
    clean = black_out(img, boxes)
    dst.parent.mkdir(parents=True, exist_ok=True)
    # Still lossless. A higher level takes seconds on a large photo.
    clean.save(dst, compress_level=1)


def black_out(img: Image.Image, boxes: list[Box]) -> Image.Image:
    """Return a copy of img with the boxes blacked out and no metadata.

    Each box is (left, top, right, bottom) in pixels of img itself.
    """
    # Pasting into a new image copies the pixels only, without EXIF or comments.
    clean = Image.new("RGB", img.size)
    clean.paste(img.convert("RGB"))

    draw = ImageDraw.Draw(clean)
    for x0, y0, x1, y1 in boxes:
        # A box dragged up or to the left arrives with its corners swapped.
        corners = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        draw.rectangle(corners, fill="black")
    return clean
