import io

from PIL import Image

from app.utils.image_ops import optimize_image_for_vlm


def test_optimize_uniform_image_skips_crop_bbox():
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color=(250, 250, 250)).save(buf, format="PNG")
    encoded = optimize_image_for_vlm(buf.getvalue())
    assert isinstance(encoded, str)
    assert encoded
