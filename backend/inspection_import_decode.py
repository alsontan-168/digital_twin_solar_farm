"""Decode bounded, explicitly mapped upload bytes without resolving user-supplied paths."""

import re
from io import BytesIO
from struct import unpack_from
from time import monotonic

from PIL import Image

from .connector_contracts import ConnectorError
from .inspection_import_contracts import MAX_FRAME_BYTES, MAX_FRAME_PIXELS, MAX_VIDEO_BYTES

DECODE_SECONDS = 2.0
FRAME_MS = 250
VIDEO_FRAME_LIMIT = 16
VIDEO_HEADER = re.compile(
    rb"YUV4MPEG2 W([1-9][0-9]{0,3}) H([1-9][0-9]{0,3}) F4:1 Ip A1:1 C420jpeg"
    rb"(?: XYSCSS=420JPEG)?(?: XCOLORRANGE=LIMITED)?\n"
)
FRAME_HEADER = b"FRAME\n"
VIDEO_LIMITS = "Use 4 fps, progressive, square pixels, 8-bit limited-range YUV 4:2:0 in a .y4m clip."
LUMA = [max(0, min(255, round((sample - 16) * 255 / 219))) for sample in range(256)]
CHROMA = [max(0, min(255, round((sample - 128) * 255 / 224) + 128)) for sample in range(256)]


def reject(code, detail):
    raise ConnectorError(422, code, detail)


def unpack_files(payload, config):
    expected = len(config.frames) if config.format == "jpeg" else 1
    max_size = MAX_FRAME_BYTES if config.format == "jpeg" else MAX_VIDEO_BYTES
    position = 0
    files = []
    for _ in range(expected):
        if len(payload) < position + 4:
            reject("truncated_upload", "Choose a file for every mapped upload.")
        size, = unpack_from(">I", payload, position)
        position += 4
        if not 0 < size <= max_size:
            reject("file_limit", f"Choose non-empty files up to {max_size // 1024} KiB each.")
        end = position + size
        if end > len(payload):
            reject("truncated_upload", "The file upload ended early. Select it again.")
        files.append(bytes(payload[position:end]))
        position = end
    if position != len(payload):
        reject("extra_upload", "Send exactly the mapped files.")
    return files


def check_dimensions(width, height):
    if not (0 < width <= 960 and 0 < height <= 544 and width * height <= MAX_FRAME_PIXELS):
        reject("pixel_limit", "Choose frames no larger than 960 × 544 pixels.")


def jpeg_dimensions(data):
    if not data.startswith(b"\xff\xd8"):
        reject("unsupported_image", "Select a JPEG image. Check the file content or re-export it.")
    if not data.endswith(b"\xff\xd9"):
        reject("invalid_image", "The JPEG is incomplete. Re-export it and upload the complete file.")
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            check_dimensions(*image.size)
            if image.mode not in ("RGB", "L") or image.getexif().get(274, 1) != 1:
                reject("unsupported_image", "Export an upright RGB or grayscale JPEG with orientation applied.")
            image.load()
            return image.size
    except (OSError, SyntaxError, Image.DecompressionBombError, ValueError) as exc:
        if isinstance(exc, ConnectorError):
            raise
        reject("invalid_image", "The JPEG could not be fully decoded. Re-export the image.")


def check_deadline(deadline):
    if monotonic() >= deadline:
        reject("decode_timeout", "Media decoding exceeded two seconds. Use smaller files.")


def selected_video(data, config, deadline):
    newline = data.find(b"\n", 0, 128)
    header = VIDEO_HEADER.fullmatch(data[:newline + 1])
    if header is None:
        reject("unsupported_video", VIDEO_LIMITS)
    width, height = (int(value) for value in header.groups())
    check_dimensions(width, height)
    if width % 2 or height % 2:
        reject("unsupported_video", "The supported Y4M encoding requires even width and height.")
    luma_bytes = width * height
    frame_bytes = luma_bytes * 3 // 2
    stride = len(FRAME_HEADER) + frame_bytes
    start = newline + 1
    frame_count, trailing = divmod(len(data) - start, stride)
    if trailing or not frame_count:
        reject("truncated_video", "The Y4M clip ends in an incomplete frame. Re-export the complete clip.")
    if frame_count > VIDEO_FRAME_LIMIT:
        reject("video_duration", "Trim the Y4M clip to four seconds or less.")
    for index in range(frame_count):
        header_start = start + index * stride
        if not data.startswith(FRAME_HEADER, header_start):
            reject("invalid_video", "Each Y4M frame must have the standard FRAME header without extensions.")
    selected = []
    for mapping in config.frames:
        check_deadline(deadline)
        index = mapping.offset_ms // FRAME_MS
        if index >= frame_count:
            reject("invalid_offset", f"Offset {mapping.offset_ms} ms is outside this clip. Select a position under {frame_count * FRAME_MS} ms.")
        offset = start + index * stride + len(FRAME_HEADER)
        pixels = jpeg_from_yuv(data[offset:offset + frame_bytes], width, height)
        check_deadline(deadline)
        if len(pixels) > MAX_FRAME_BYTES:
            reject("frame_limit", "The extracted JPEG exceeds 512 KiB. Use a smaller clip.")
        selected.append((pixels, (width, height)))
    return selected, frame_count * FRAME_MS


def jpeg_from_yuv(frame, width, height):
    luma_bytes = width * height
    chroma_bytes = luma_bytes // 4
    size = (width, height)
    uv_size = (width // 2, height // 2)
    y = Image.frombytes("L", size, frame[:luma_bytes]).point(LUMA)
    u = Image.frombytes("L", uv_size, frame[luma_bytes:luma_bytes + chroma_bytes])
    v = Image.frombytes("L", uv_size, frame[luma_bytes + chroma_bytes:])
    image = Image.merge("YCbCr", (y, *(plane.point(CHROMA).resize(size, Image.Resampling.BILINEAR) for plane in (u, v))))
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90, subsampling=2)
    return buffer.getvalue()


def decode(payload, config):
    deadline = monotonic() + DECODE_SECONDS
    files = unpack_files(payload, config)
    if config.format == "y4m":
        selected, duration = selected_video(files[0], config, deadline)
        return files, selected, duration
    frames = []
    for data in files:
        frames.append((data, jpeg_dimensions(data)))
        check_deadline(deadline)
    return files, frames, None
