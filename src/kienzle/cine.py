"""Frame-by-frame ultrasound conversion. No patient metadata is copied to MP4."""

from fractions import Fraction
from io import BytesIO

import av
import numpy as np
from PIL import Image
from pydicom.encaps import generate_frames
from pydicom.pixels import iter_pixels
from pydicom.uid import JPEGBaseline8Bit, UID

from .images import check_pixels

TIME_BASE = Fraction(1, 1_000_000)
MAX_FRAMES = 4096
MAX_PIXELS = 1_073_741_824


def check_codec():
    av.Codec("libx264", "w")
    av.Codec("h264", "r")


def timing(ds, count, fallback):
    """Return presentation times in microseconds and nominal frames per second."""
    vector = ds.get("FrameTimeVector")
    interval = float(ds.get("FrameTime") or 0)
    if vector is not None:
        if len(vector) != count or float(vector[0]) != 0:
            raise ValueError("Ungültiger FrameTimeVector")
        points = [0]
        total = 0.0
        for item in vector[1:]:
            delta = float(item)
            if not 0 < delta <= 60000:
                raise ValueError("Ungültiger Zeitabstand")
            total += delta
            points.append(round(total * 1000))
        fps = 1000 / float(vector[-1])
    else:
        if interval:
            fps = 1000 / interval
        else:
            fps = float(ds.get("CineRate") or ds.get("RecommendedDisplayFrameRate") or fallback)
        if not 1 / 60 <= fps <= 1000:
            raise ValueError("Ungültige Bildrate")
        points = [round(i * 1_000_000 / fps) for i in range(count)]
    if not 1 / 60 <= fps <= 1000 or any(b <= a for a, b in zip(points, points[1:])):
        raise ValueError("Ungültige Zeitachse")
    return points, Fraction(fps).limit_denominator(10000)


def frames(ds, syntax, count, w, h, channels):
    if syntax == JPEGBaseline8Bit:
        # Keep JPEG decoding compatible with the Pillow version in Debian 12.
        for data in generate_frames(ds.PixelData, number_of_frames=count):
            with Image.open(BytesIO(data), formats=["JPEG"]) as jpeg:
                if jpeg.size != (w, h) or jpeg.mode != ("L" if channels == 1 else "RGB"):
                    raise ValueError("JPEG passt nicht zum DICOM-Kopf")
                yield np.asarray(jpeg)
        return
    if not UID(syntax).is_compressed:
        size = count * w * h * (2 if ds.PhotometricInterpretation == "YBR_FULL_422" else channels)
        if len(ds.PixelData) not in (size, size + size % 2):
            raise ValueError("Unvollständige Bildfolge")
    yield from iter_pixels(ds)


def _verify(buffer, shape, points):
    buffer.seek(0)
    with av.open(buffer, mode="r", format="mp4") as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_count = 2
        if stream.codec_context.name != "h264":
            raise ValueError("Falscher Videocodec")
        for frame, expected in zip(container.decode(video=0), points, strict=True):
            if (frame.width, frame.height) != shape or frame.pts is None:
                raise ValueError("Fehler beim Rücklesen der MP4")
            if abs(frame.pts * frame.time_base - expected * TIME_BASE) > TIME_BASE:
                raise ValueError("Abweichende Zeitachse der MP4")


def cine_mp4(ds, syntax, fallback_fps):
    count = int(ds.NumberOfFrames)
    w, h, _, channels = check_pixels(ds)
    if not 2 <= count <= MAX_FRAMES or max(w, h) > 4096 or count * w * h > MAX_PIXELS:
        raise ValueError("Bildfolge außerhalb der Grenzen")
    points, rate = timing(ds, count, fallback_fps)
    # Pad the outer edge only. Never crop an odd row or column of a frame.
    shape = (w + w % 2, h + h % 2)
    result = BytesIO()
    with av.open(result, mode="w", format="mp4") as output:
        stream = output.add_stream("libx264", rate=rate)
        stream.width, stream.height = shape
        stream.pix_fmt = "yuv420p"
        stream.time_base = TIME_BASE
        stream.codec_context.time_base = TIME_BASE
        stream.codec_context.thread_count = 2
        options = {"preset": "veryfast", "crf": "16", "tune": "zerolatency"}
        # Some FFmpeg builds parse the generic "profile" option as an integer.
        # Use PyAV's named profile when available, otherwise libx264's option.
        if "Baseline" in getattr(stream.codec_context, "profiles", ()):
            stream.codec_context.profile = "Baseline"
        else:
            options["profile"] = "baseline"
        stream.options = options
        source = frames(ds, syntax, count, w, h, channels)
        for pixels, stamp in zip(source, points, strict=True):
            expected = (h, w) if channels == 1 else (h, w, 3)
            if pixels.shape != expected or pixels.dtype != np.uint8:
                raise ValueError("Unpassende Bildmatrix")
            if (w, h) != shape:
                pad = [(0, h % 2), (0, w % 2)] + ([(0, 0)] if channels == 3 else [])
                pixels = np.pad(pixels, pad, mode="edge")
            frame = av.VideoFrame.from_ndarray(
                np.ascontiguousarray(pixels), format="gray" if channels == 1 else "rgb24"
            )
            frame.pts = stamp
            frame.time_base = TIME_BASE
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    _verify(result, shape, points)
    return result.getvalue()
