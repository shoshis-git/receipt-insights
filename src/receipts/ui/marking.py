"""Drawing rectangles on an image in the browser."""
MARK_COLOR = "rgba(0, 0, 0, 0.6)"  # shows what is under the mark
MAX_HEIGHT = 700


def mark_rectangles(
    image: bytes, size: tuple[int, int], initial: list[dict], key: str
) -> list[dict]:
    """Show the image and return the marks: left, top, width and height in its pixels.

    initial must stay the same for one key, or the component starts over.
    """
    # The component can be loaded only inside a running Streamlit server.
    from streamlit_drawable_canvas import boxes_to_drawing, st_canvas

    width, height = size
    result = st_canvas(
        drawing_mode="labeled_rect",
        fill_color=MARK_COLOR,
        stroke_color="#000000",
        stroke_width=1,
        background_image=image,
        initial_drawing=boxes_to_drawing(initial, stroke_width=1, fill_color=MARK_COLOR),
        width=width,
        height=height,
        max_display_height=MAX_HEIGHT,
        key=key,
    )
    return result.boxes
