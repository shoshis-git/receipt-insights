from PIL import Image, ImageDraw

from receipts.image_prep import prepare
from receipts.redact import black_out, redact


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


def test_redacted_pixels_are_black_and_metadata_removed(tmp_path):
    img = Image.new("RGB", (100, 100), "white")

    redact(img, [(10, 10, 30, 30)], tmp_path / "a.png")

    with Image.open(tmp_path / "a.png") as out:
        assert out.getpixel((20, 20)) == (0, 0, 0)
        assert out.getpixel((50, 50)) == (255, 255, 255)
        assert not out.getexif()


def test_phone_photo_metadata_is_not_saved(tmp_path):
    photo = Image.new("RGB", (100, 100), "white")
    exif = photo.getexif()
    exif[271] = "PhoneMaker"
    photo.save(tmp_path / "raw.jpg", exif=exif, comment=b"private note")

    with Image.open(tmp_path / "raw.jpg") as img:
        redact(img, [], tmp_path / "out.jpg")

    saved = (tmp_path / "out.jpg").read_bytes()
    assert b"PhoneMaker" not in saved
    assert b"private note" not in saved


def test_box_dragged_backwards_is_still_redacted(tmp_path):
    img = Image.new("RGB", (100, 100), "white")

    redact(img, [(30, 30, 10, 10)], tmp_path / "a.png")

    with Image.open(tmp_path / "a.png") as out:
        assert out.getpixel((20, 20)) == (0, 0, 0)


def test_png_is_saved_with_fast_compression_and_exact_pixels(tmp_path):
    img = Image.effect_noise((200, 300), 60).convert("RGB")

    redact(img, [(10, 10, 30, 30)], tmp_path / "a.png")

    assert b"IDAT\x78\x01" in (tmp_path / "a.png").read_bytes()  # zlib's fastest level
    with Image.open(tmp_path / "a.png") as out:
        assert out.tobytes() == black_out(img, [(10, 10, 30, 30)]).tobytes()


def test_original_image_is_not_changed(tmp_path):
    img = Image.new("RGB", (100, 100), "white")

    redact(img, [(10, 10, 30, 30)], tmp_path / "a.png")

    assert img.getextrema() == ((255, 255), (255, 255), (255, 255))


def test_output_folder_is_created(tmp_path):
    dst = tmp_path / "redacted" / "a.png"

    redact(Image.new("RGB", (10, 10)), [], dst)

    assert dst.exists()
