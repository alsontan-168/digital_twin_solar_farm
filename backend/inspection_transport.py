"""Verify the same selected pixels in Solar MCP and the serialized SDK request."""

import base64
from hashlib import sha256

from agents import ToolOutputImage, ToolOutputText

from .platform_contracts import ImageReceipt
from .platform_model import IMAGE_TOKEN_CEILING, input_ceiling

IMAGE_TOKEN_RESERVE = 2_000


def image_receipt(evidence_id, media_type, data):
    return ImageReceipt(evidence_id=evidence_id, media_type=media_type, sha256=sha256(data).hexdigest(), byte_count=len(data))


def match_image(expected, media_type, data):
    actual = image_receipt(expected["evidence_id"], media_type, base64.b64decode(data, validate=True))
    if any(expected[key] != value for key, value in actual.model_dump().items()):
        raise ValueError("Image content differs from its evidence receipt.")
    return actual


def verify_mcp_images(frames, expected):
    for frame, wanted in zip(frames, expected, strict=True):
        if frame.type != "image":
            raise ValueError("Expected an MCP image.")
        match_image(wanted, frame.mimeType, frame.data)


def as_sdk_images(text, frames):
    return [ToolOutputText(text=text), *(ToolOutputImage(image_url=f"data:{frame.mimeType};base64,{frame.data}")
                                          for frame in frames)]


def verified_input(body, exchange, operation, fail, *, deny_unselected=False):
    count, images = input_ceiling(body)
    if images == 0:
        if exchange is not None:
            raise fail("missing_input", "The selected pixels were missing from the model request.")
        return count, images, {}
    if deny_unselected and exchange is None:
        raise fail("out_of_scope", "Conversation tasks may send only pixels authorized by a selected frame read.")
    try:
        call_id, expected_text, expected_images = exchange
        call = next(item for item in body["input"] if item.get("type") == "function_call" and item.get("call_id") == call_id)
        output = next(item["output"] for item in body["input"]
                      if item.get("type") == "function_call_output" and item.get("call_id") == call_id)
        if (call["name"] != operation or images != len(expected_images) or len(output) != images + 1
                or output[0] != {"type": "input_text", "text": expected_text}):
            raise ValueError()
        verified = []
        for item, expected in zip(output[1:], expected_images, strict=True):
            media, encoded = item["image_url"].split(";base64,", 1)
            if item["type"] != "input_image" or media != f"data:{expected['media_type']}":
                raise ValueError()
            verified.append(match_image(expected, expected["media_type"], encoded))
    except (TypeError, ValueError, KeyError, StopIteration) as exc:
        raise fail("missing_input", "Serialized image inputs did not match the authorized inspection pixels.") from exc
    extras = {"inspection_images": verified, "inspection_tool_call_id": call_id}
    # Both sources enforce the documented inspection-frame size limit.
    return count - images * IMAGE_TOKEN_CEILING + images * IMAGE_TOKEN_RESERVE, images, extras
