"""Convert single frames only. Verify PNG by reading its decoded pixels back."""

from io import BytesIO

from PIL import Image, ImageChops
from pydicom.encaps import generate_frames
from pydicom.uid import UID, JPEGBaseline8Bit

from .files import publish, read


def dimensions(width, height):
    if min(width, height) < 1 or max(width, height) > 8192 or width * height > 16_777_216:
        raise ValueError("Bildabmessungen außerhalb des unterstützten Bereichs")


def png(image):
    buf = BytesIO()
    image.save(buf, format="PNG", compress_level=4)
    buf.seek(0)
    with Image.open(buf, formats=["PNG"]) as check:
        if (
            image.mode != check.mode
            or image.size != check.size
            or ImageChops.difference(check, image).getbbox() is not None
        ):
            raise ValueError("PNG-Pixelvergleich fehlgeschlagen")
    return buf.getvalue()


def convert_bmp(source, target):
    if target.suffix.lower() != ".png":
        raise ValueError("Zieldatei muss auf .png enden")
    with Image.open(BytesIO(read(source, 128 * 1024**2)), formats=["BMP"]) as original:
        dimensions(*original.size)
        if original.mode not in {"L", "RGB", "P", "1"}:
            raise ValueError("BMP-Farbmodus nicht unterstützt")
        publish(target, png(original.convert("RGB")))


def check_pixels(ds):
    w, h = int(ds.Columns), int(ds.Rows)
    dimensions(w, h)
    color = str(ds.PhotometricInterpretation)
    channels = int(ds.SamplesPerPixel)
    if (
        (int(ds.BitsAllocated), int(ds.BitsStored), int(ds.HighBit), int(ds.PixelRepresentation))
        != (8, 8, 7, 0)
        or (color, channels)
        not in {("MONOCHROME2", 1), ("RGB", 3), ("YBR_FULL", 3), ("YBR_FULL_422", 3)}
        or (channels == 3 and ds.get("PlanarConfiguration") not in (0, 1))
    ):
        raise ValueError("Bildformat nicht unterstützt")
    return w, h, color, channels


def single_frame(ds, syntax):
    w, h, color, channels = check_pixels(ds)
    if int(ds.get("NumberOfFrames", 1)) != 1:
        raise ValueError("Einzelbild erwartet")
    if syntax == JPEGBaseline8Bit:
        # Pillow on Debian 12 predates pydicom's Pillow plugin. Decode the
        # encapsulated baseline frame explicitly without a second YBR transform.
        frames = generate_frames(ds.PixelData, number_of_frames=1)
        frame = next(frames)
        if next(frames, None) is not None:
            raise ValueError("Mehrere JPEG-Bilder")
        with Image.open(BytesIO(frame), formats=["JPEG"]) as jpeg:
            if jpeg.size != (w, h) or jpeg.mode != ("L" if channels == 1 else "RGB"):
                raise ValueError("JPEG passt nicht zum DICOM-Kopf")
            return png(jpeg)
    if not UID(syntax).is_compressed:
        size = w * h * (2 if color == "YBR_FULL_422" else channels)
        if len(ds.PixelData) not in (size, size + size % 2):
            raise ValueError("Unvollständige Pixeldaten")
    pixels = ds.pixel_array
    if pixels.shape != ((h, w) if channels == 1 else (h, w, 3)) or pixels.dtype.name != "uint8":
        raise ValueError("Unpassende Pixelmatrix")
    return png(Image.fromarray(pixels))
