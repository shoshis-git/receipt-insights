from PIL import Image, ImageDraw

from receipts.image_prep import prepare


def test_rotated_phone_photo_is_upright(tmp_path):
    img = Image.new("RGB", (200, 100))
    exif = img.getexif()
    exif[274] = 6
    img.save(tmp_path / "r.jpg", exif=exif)

    out = prepare(tmp_path / "r.jpg")

    assert out.height > out.width


def test_receipt_is_cropped_from_dark_background(tmp_path):
    img = Image.new("RGB", (400, 600), (40, 40, 40))
    draw = ImageDraw.Draw(img)
    draw.rectangle((100, 100, 299, 499), fill=(230, 230, 230))
    for y in range(130, 480, 30):
        draw.rectangle((120, y, 270, y + 8), fill=(30, 30, 30))
    img.save(tmp_path / "r.png")

    out = prepare(tmp_path / "r.png")

    # The whole receipt stays, with at most a small margin around it.
    assert 200 <= out.width <= 230
    assert 400 <= out.height <= 430


def test_photo_without_clear_borders_stays_whole(tmp_path):
    # Bright on the left, fading to dark: no receipt outline to rely on.
    img = Image.linear_gradient("L").rotate(90).resize((300, 400)).convert("RGB")
    img.save(tmp_path / "r.png")

    assert prepare(tmp_path / "r.png").size == (300, 400)


def test_receipt_split_in_two_is_not_cropped_to_one_part(tmp_path):
    img = Image.new("RGB", (400, 600), (40, 40, 40))
    draw = ImageDraw.Draw(img)
    draw.rectangle((100, 50, 299, 349), fill=(230, 230, 230))
    draw.rectangle((100, 390, 299, 549), fill=(230, 230, 230))
    img.save(tmp_path / "r.png")

    assert prepare(tmp_path / "r.png").size == (400, 600)


def test_faded_receipt_gets_more_contrast(tmp_path):
    img = Image.new("RGB", (200, 300), (200, 200, 200))
    ImageDraw.Draw(img).rectangle((50, 50, 150, 100), fill=(150, 150, 150))
    img.save(tmp_path / "r.png")

    darkest, brightest = prepare(tmp_path / "r.png").convert("L").getextrema()

    assert brightest - darkest > 200
