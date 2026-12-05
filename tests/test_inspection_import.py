"""Imported inspection media: the setup boundary, exact bytes, grants and selected-frame chat reads."""

from functools import cache
from io import BytesIO
from struct import pack

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.api import create_app

ASSET = "INV-09.PV07"
OTHER_STRING = "INV-09.PV08"


@cache
def jpeg_bytes():
    """A small operator photo: a module row with one warm band, encoded once per test session."""
    image = Image.new("RGB", (320, 240), (32, 48, 96))
    draw = ImageDraw.Draw(image)
    for column in range(0, 320, 40):
        draw.rectangle([column + 2, 60, column + 36, 180], fill=(40, 70, 140))
    draw.rectangle([82, 60, 116, 180], fill=(230, 150, 40))
    out = BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def config(**overrides):
    return {
        "name": "Operator inspection",
        "kind": "inspection_media",
        "format": "jpeg",
        "asset_id": ASSET,
        "captured_at": "2026-11-23T13:14:15+08:00",
        "media_provenance": "generated",
        "radiometry_provenance": "unavailable",
        "frames": [{"view": "ir_detail", "target_roi": [5, 5, 40, 40],
                    "target_module_ids": [ASSET + ".M01"]}],
        **overrides,
    }


def packet(*files):
    return b"".join(pack(">I", len(data)) + data for data in files)


def make_source(client, **overrides):
    response = client.post("/api/connectors", json=config(**overrides))
    assert response.status_code == 201, response.text
    source = response.json()
    return source, f"/api/connectors/{source['id']}"


def stage(client, url, payload, revision=1):
    result = client.post(f"{url}/test", params={"config_revision": revision}, content=payload)
    assert result.status_code == 200, result.text
    return result.json()


def enable(client, url, tested, assets=(ASSET,), identities=("alice",)):
    response = client.patch(url, json={"revision": tested["revision"], "enabled": True, "resources": assets,
                                   "grants": [{"role": "field_ops_manager", "identities": identities}]})
    assert response.status_code == 200, response.text
    return response.json()


def test_selected_inspection_frames_have_a_setup_boundary_and_keep_their_exact_bytes(tmp_path):
    original = jpeg_bytes()
    with TestClient(create_app(tmp_path / "farm.sqlite")) as client:
        source, url = make_source(client)
        assert not source["enabled"]
        tested = stage(client, url, packet(original))
        assert tested["passed"], tested
        capture = tested["capture"]
        frame, = capture["frames"]
        artifact_url = f"/api/evidence/{frame['id']}/content"
        setup_url = f"{url}/preview/{frame['id']}?revision={tested['revision']}"
        assert client.get(artifact_url).status_code == 404
        assert client.get(setup_url).content == original
        assert client.get(setup_url + "&demo_persona_id=bob").status_code == 403
        assert capture["captured_at"] == "2026-11-23T13:14:15+08:00"
        assert capture["radiometry_provenance"] == "unavailable"
        assert all(capture[key] is None for key in ("t_min_c", "t_max_c", "t_ref_median_c", "delta_t_c", "emissivity"))
        assert capture["reference_asset_id"] is None and not capture["aligned"]
        enabled = enable(client, url, tested)
        assert client.get(setup_url).status_code == 404
        assert client.get(artifact_url).content == original
        assert client.get(artifact_url, params={"demo_persona_id": "bob"}).status_code == 404
        listing = "/api/inspection-media/imports"
        assert client.get(listing, params={"asset_id": ASSET}).json() == [capture]
        assert client.get(listing, params={"asset_id": OTHER_STRING}).json() == []
        assert client.get(listing, params={"asset_id": ASSET, "demo_persona_id": "bob"}).json() == []
        assert client.patch(url, json={"revision": enabled["revision"], "enabled": False}).status_code == 200
        assert client.get(artifact_url).status_code == 404
        assert client.get(listing, params={"asset_id": ASSET}).json() == []


def clip(*levels):
    header = b"YUV4MPEG2 W16 H16 F4:1 Ip A1:1 C420jpeg XYSCSS=420JPEG\n"
    return header + b"".join(b"FRAME\n" + bytes([level]) * 256 + bytes([128]) * 128 for level in levels)


def video_config():
    return {"format": "y4m", "frames": [
        {"view": "rgb_wide", "target_roi": [0, 0, 16, 16], "target_module_ids": [ASSET + ".M01"], "offset_ms": 500},
        {"view": "rgb_detail", "target_roi": [0, 0, 8, 8], "target_module_ids": [ASSET + ".M01"], "offset_ms": 0},
    ]}


def test_video_keeps_original_and_exact_offsets_and_rejects_corruption(tmp_path):
    original = clip(16, 90, 235)
    with TestClient(create_app(tmp_path / "farm.sqlite")) as client:
        _, url = make_source(client, **video_config())
        for payload, code in ((original[:-1], "truncated_video"), (clip(90), "invalid_offset"),
                              (b"\x00\x00\x00\x18ftypmp42", "unsupported_video"), (clip(*([90] * 17)), "video_duration")):
            result = stage(client, url, packet(payload))
            assert not result["passed"] and result["issues"][0]["code"] == code
        tested = stage(client, url, packet(original))
        capture = tested["capture"]
        original_ref, = capture["originals"]
        assert capture["video_duration_ms"] == 750
        assert [frame["offset_ms"] for frame in capture["frames"]] == [500, 0]
        assert all(frame["original_id"] == original_ref["id"] for frame in capture["frames"])
        urls = [f"/api/evidence/{frame['id']}/content" for frame in capture["frames"]]
        previews = [client.get(f"{url}/preview/{frame['id']}?revision={tested['revision']}").content
                    for frame in capture["frames"]]
        enable(client, url, tested)
        assert [client.get(frame_url).content for frame_url in urls] == previews
        assert client.get(f"/api/evidence/{original_ref['id']}/content").content == original
        white, black = [Image.open(BytesIO(data)).getpixel((8, 8)) for data in previews]
        assert white == (255, 255, 255)
        assert black == (0, 0, 0)


def test_bound_private_field_ops_selection_reaches_sdk_and_keeps_receipts(tmp_path, monkeypatch):
    import base64
    import json
    from hashlib import sha256

    import httpx

    from tests.model_proxy_fakes import eventually, scope_proxy, tool_response
    from tests.test_operations import answer
    from tests.test_persona_dms import dm, path, send

    scope_proxy(monkeypatch)
    requests = []
    selection = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            assert [tool["name"] for tool in body["tools"]] == ["get_selected_frames"]
            return tool_response(1, "get_selected_frames")
        return answer(2, f"The uploaded IR view has a contrasting band. {selection[0]} is colorized snapshot evidence with no numeric temperature.")

    app = create_app(tmp_path / "farm.sqlite", operations_transport=httpx.MockTransport(proxy))
    with TestClient(app) as client:
        _, jpeg_url = make_source(client)
        jpeg = stage(client, jpeg_url, packet(jpeg_bytes()))
        enable(client, jpeg_url, jpeg)
        _, clip_url = make_source(client, **video_config())
        video = stage(client, clip_url, packet(clip(16, 90, 235)))
        enable(client, clip_url, video)
        selection.extend([jpeg["capture"]["frames"][0]["id"], video["capture"]["frames"][0]["id"]])
        thread = dm(client, "alice", "field_ops_manager")
        profile = client.get("/api/agents/field_ops_manager/profile",
                             params={"conversation_id": thread["id"], "asset_id": ASSET}).json()
        assert {grant["source_id"] for grant in profile["inspection_grants"]} == {
            jpeg["capture"]["source_id"], video["capture"]["source_id"],
        }
        assert "get_selected_frames" not in profile["tools"]
        platform = dm(client, "alice", "platform_engineer")
        bob = dm(client, "bob", "field_ops_manager")
        for persona, conversation, asset in (("alice", platform, ASSET), ("bob", bob, ASSET),
                                             ("alice", thread, OTHER_STRING)):
            refused = send(client, persona, conversation, f"wrong-{persona}-{asset.replace('.', '-')}", "Inspect these views.",
                           asset_id=asset, inspection_frame_ids=selection)
            assert refused.status_code == 403, refused.text
        reply = send(client, "alice", thread, "select-media", "Describe the two visible textures.",
                     asset_id=ASSET, inspection_frame_ids=selection)
        assert reply.status_code == 202, reply.text
        params = {"message_ids": reply.json()["message_id"]}
        turn = eventually(lambda: client.get(path(thread), params=params).json()["turns"],
                          lambda turns: turns and turns[0]["task"]["state"] in ("done", "blocked"), seconds=10)[0]
        assert turn["task"]["state"] == "done", turn
        assert turn["reply"]["actor_id"] == "field_ops_manager" and selection[0] in turn["reply"]["text"]
        assert len(requests) == 2 and requests[-1]["tool_choice"] == "none"
        output = next(item["output"] for item in requests[-1]["input"] if item.get("type") == "function_call_output")
        payload = json.loads(output[0]["text"])
        assert [row["frame"]["id"] for row in payload["data"]["selection"]] == selection
        served = [client.get(f"/api/evidence/{item}/content").content for item in selection]
        assert [base64.b64decode(block["image_url"].split(",", 1)[1]) for block in output[1:]] == served
        observed = turn["runtime_observed"]
        assert [row["image_count"] for row in observed["requests"]] == [0, 2]
        receipts = observed["requests"][-1]["inspection_images"]
        assert [item["evidence_id"] for item in receipts] == selection
        assert [item["sha256"] for item in receipts] == [sha256(data).hexdigest() for data in served]
        assert client.get(path(thread), params={**params, "demo_persona_id": "bob"}).status_code == 404


def test_invalid_mappings_and_unavailable_uploads_are_actionable(tmp_path):
    jpeg = jpeg_bytes()
    with TestClient(create_app(tmp_path / "farm.sqlite")) as client:
        for overrides, status, explanation in (
            ({"asset_id": "INV-09"}, 422, "platform string ID"),
            ({"asset_id": "PLANT"}, 422, "platform string ID"),
            ({"captured_at": "2026-11-23T13:14:15+00:60"}, 422, "UTC offset"),
            ({"captured_at": 1_764_000_000}, 422, "UTC offset"),
            ({"radiometry_provenance": "measured", "t_max_c": 57}, 422, "unavailable"),
            ({"wind_m_s": -1}, 422, "wind_m_s"),
            ({"viewing_angle_deg": 99}, 422, "viewing_angle_deg"),
            ({"frames": [{"view": "ir_detail", "target_roi": [0, 0, 30, 30],
                          "target_module_ids": [OTHER_STRING + ".M01"]}]}, 422, "module IDs within the string"),
        ):
            refused = client.post("/api/connectors", json=config(**overrides))
            assert refused.status_code == status, refused.text
            assert explanation in refused.json()["detail"]["detail"]
        _, url = make_source(client)
        empty = stage(client, url, b"")
        assert not empty["passed"] and empty["issues"][0]["code"] == "truncated_upload"
        large = client.post(f"{url}/test?config_revision=1", content=b"x" * (6 * 1024 * 1024 + 5))
        assert large.status_code == 413 and large.json()["detail"]["code"] == "upload_limit"
        pixel_limit = BytesIO()
        Image.new("RGB", (961, 544)).save(pixel_limit, "JPEG")
        for payload, code in ((packet(jpeg[:-2]), "invalid_image"), (packet(jpeg)[:-3], "truncated_upload"),
                              (packet(b"/tmp/inspection.jpg"), "unsupported_image"),
                              (packet(pixel_limit.getvalue()), "pixel_limit"),
                              (packet(b"x" * (512 * 1024 + 1)), "file_limit")):
            result = stage(client, url, payload)
            assert not result["passed"] and result["capture"] is None and result["issues"][0]["code"] == code
        _, out_of_bounds = make_source(client, frames=[
            {"view": "ir_detail", "target_roi": [0, 0, 10000, 10000], "target_module_ids": [ASSET + ".M01"]},
        ])
        assert stage(client, out_of_bounds, packet(jpeg))["issues"][0]["code"] == "invalid_geometry"


def test_streamed_upload_can_neither_approve_new_mapping_nor_replace_its_preview(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    import httpx

    from tests.sse import serve

    app = create_app(tmp_path / "farm.sqlite")
    received, release = Event(), Event()

    async def watch(scope, receive, send):
        async def body():
            event = await receive()
            if event.get("body") and event.get("more_body"):
                received.set()
            return event
        marked = scope["type"] == "http" and (b"x-test-stream", b"held") in scope["headers"]
        await app(scope, body if marked else receive, send)

    original = packet(jpeg_bytes())

    def delayed_body():
        yield original[:4]
        assert release.wait(8)
        yield original[4:]

    with serve(watch) as port, httpx.Client(base_url=f"http://127.0.0.1:{port}") as client, \
            ThreadPoolExecutor(max_workers=1) as pending:
        _, url = make_source(client)
        delayed = pending.submit(client.post, f"{url}/test?config_revision=1", content=delayed_body(),
                                 headers={"x-test-stream": "held"})
        try:
            assert received.wait(6)
            revised = client.patch(url, json={"revision": 1, "replace_snapshot": True}).json()
            current = stage(client, url, original, revision=2)
            assert current["configuration_revision"] == revised["configuration_revision"] == 2
        finally:
            release.set()
        stale = delayed.result(timeout=8)
        assert stale.status_code == 409 and stale.json()["detail"]["code"] == "stale_configuration"
        connector, = client.get("/api/connectors").json()
        assert connector["last_test"] == current
        enable(client, url, current)


def test_changed_source_revision_cancels_vision_and_keeps_unconfirmed_charge(tmp_path, monkeypatch):
    import asyncio
    import json
    from threading import Event

    import httpx

    from tests.model_proxy_fakes import eventually, scope_proxy, tool_response
    from tests.test_persona_dms import dm, path, send

    scope_proxy(monkeypatch)
    delivered, cancelled = Event(), Event()
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            return tool_response(1, "get_selected_frames")
        output = next(item["output"] for item in body["input"] if item.get("type") == "function_call_output")
        assert output[1]["type"] == "input_image"
        delivered.set()
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    with TestClient(create_app(tmp_path / "farm.sqlite",
                               operations_transport=httpx.MockTransport(proxy))) as client:
        _, url = make_source(client)
        staged = stage(client, url, packet(jpeg_bytes()))
        active = enable(client, url, staged)
        frame_id = staged["capture"]["frames"][0]["id"]
        thread = dm(client, "alice", "field_ops_manager")
        posted = send(client, "alice", thread, "renamed-during-stream", "Read the selected view.",
                      asset_id=ASSET, inspection_frame_ids=[frame_id])
        assert posted.status_code == 202
        assert delivered.wait(8)
        renamed = client.patch(url, json={"revision": active["revision"], "config": config(name="Renamed")})
        assert renamed.status_code == 200 and renamed.json()["enabled"]
        assert renamed.json()["configuration_revision"] == active["configuration_revision"]
        assert cancelled.wait(8)
        params = {"message_ids": posted.json()["message_id"]}
        turn = eventually(lambda: client.get(path(thread), params=params).json()["turns"],
                          lambda turns: turns and turns[0]["task"]["state"] == "blocked", seconds=10)[0]
        assert turn["task"]["code"] == "source_revoked" and turn["reply"] is None
        assert turn["runtime_observed"]["unconfirmed_microusd"] > 0
        assert len(requests) == 2
        assert client.get(f"/api/evidence/{frame_id}/content").status_code == 200


def test_revoked_grant_blocks_pixels_and_hides_transcript_even_after_reenable(tmp_path, monkeypatch):
    import asyncio
    import json
    from threading import Event

    import httpx

    from tests.model_proxy_fakes import scope_proxy
    from tests.test_persona_dms import dm, path, send

    scope_proxy(monkeypatch)
    requested, cancelled = Event(), Event()
    seen = []

    async def proxy(request):
        seen.append(json.loads(request.content))
        requested.set()
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    with TestClient(create_app(tmp_path / "farm.sqlite",
                               operations_transport=httpx.MockTransport(proxy))) as client:
        _, url = make_source(client, **video_config())
        staged = stage(client, url, packet(clip(16, 90, 235)))
        active = enable(client, url, staged)
        capture = staged["capture"]
        frame_id = capture["frames"][0]["id"]
        forbidden_original = capture["originals"][0]["id"]
        thread = dm(client, "alice", "field_ops_manager")
        assert send(client, "alice", thread, "original-is-not-frame", "Read this original.",
                    asset_id=ASSET, inspection_frame_ids=[forbidden_original]).status_code == 403
        response = send(client, "alice", thread, "revoked-before-read", "Read the selected view.",
                        asset_id=ASSET, inspection_frame_ids=[frame_id])
        assert response.status_code == 202
        assert requested.wait(8)
        revoked = client.patch(url, json={"revision": active["revision"], "grants": []})
        assert revoked.status_code == 200 and revoked.json()["enabled"]
        assert cancelled.wait(8)
        for artifact in (frame_id, forbidden_original):
            assert client.get(f"/api/evidence/{artifact}/content").status_code == 404
        params = {"message_ids": response.json()["message_id"]}
        assert client.get(path(thread), params=params).json()["turns"] == []
        enabled = enable(client, url, revoked.json())
        assert client.get(path(thread), params=params).json()["turns"] == []
        assert client.get(f"/api/evidence/{frame_id}/content").status_code == 200
        assert client.delete(url, params={"revision": enabled["revision"]}).status_code == 204
        assert client.get(f"/api/evidence/{frame_id}/content").status_code == 404
        assert len(seen) == 1 and "input_image" not in json.dumps(seen[0])
