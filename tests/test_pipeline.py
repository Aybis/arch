"""End-to-end tests for custom LLM formats, layout/builder, PNG/SVG/HTML/MD outputs, and FastAPI routes."""
from __future__ import annotations

import io
import json
import re
import shutil
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm_client import (
    LLMError,
    build_anthropic_request,
    build_openai_request,
    build_refinement_messages,
    call_llm_raw,
    extract_json_object,
    normalize_anthropic_url,
    normalize_openai_url,
)
from app.main import app
from app.models import DiagramSpec, GenerateRequest, LLMConfig, ReferenceImage, RevisionEntry
from app.pipeline import materialize_spec


SAMPLE_SPEC_DICT = {
    "title": "Demo Microservice Stack",
    "kicker": "architecture / test",
    "lede": "Client traffic passes through API Gateway to a Node service and PostgreSQL.",
    "lang": "en",
    "show_canvas_legend": True,
    "architecture_summary": "Requests flow from the browser through API Gateway into the App Service, which reads and writes PostgreSQL while caching in Redis.",
    "key_flows": [
        "1. Browser sends HTTPS request to API Gateway.",
        "2. API Gateway forwards to App Service.",
        "3. App Service queries PostgreSQL and Redis.",
    ],
    "icons": [
        {"key": "client", "spec": "client"},
        {"key": "apigw", "spec": "apigw"},
        {"key": "ec2", "spec": "ec2"},
        {"key": "db", "spec": "db"},
        {"key": "redis", "spec": "redis"},
    ],
    "groups": [
        {
            "id": "aws_cloud",
            "label": "AWS Cloud",
            "style": "aws",
            "icon": "ec2",
            "parent_id": None,
        },
        {
            "id": "app_tier",
            "label": "Compute Tier",
            "style": "gb",
            "icon": None,
            "parent_id": "aws_cloud",
        },
    ],
    "nodes": [
        {
            "id": "browser",
            "name": "Web Client",
            "role": "browser app",
            "icon": "client",
            "group_id": None,
            "tile_style": "default",
            "row": 0,
            "col": 0,
        },
        {
            "id": "gateway",
            "name": "API Gateway",
            "role": "edge routing",
            "icon": "apigw",
            "group_id": "aws_cloud",
            "tile_style": "bare",
            "row": 0,
            "col": 1,
        },
        {
            "id": "service",
            "name": "Core API",
            "role": "http server",
            "icon": "ec2",
            "group_id": "app_tier",
            "tile_style": "default",
            "row": 0,
            "col": 2,
        },
        {
            "id": "database",
            "name": "Primary DB",
            "role": "postgres store",
            "icon": "db",
            "group_id": "app_tier",
            "tile_style": "default",
            "row": 1,
            "col": 2,
        },
        {
            "id": "cache",
            "name": "Session Cache",
            "role": "redis memory",
            "icon": "redis",
            "group_id": "app_tier",
            "tile_style": "default",
            "row": 1,
            "col": 1,
        },
    ],
    "edges": [
        {"from": "browser", "to": "gateway", "label": "HTTPS", "kind": "primary"},
        {"from": "gateway", "to": "service", "label": "REST", "kind": "primary"},
        {"from": "service", "to": "database", "label": "SQL", "kind": "internal"},
        {"from": "service", "to": "cache", "label": "GET/SET", "kind": "internal", "dashed": True},
    ],
}


def test_url_normalization_and_request_builders():
    assert normalize_openai_url("https://api.openai.com/v1") == "https://api.openai.com/v1/chat/completions"
    assert normalize_openai_url("https://proxy.example.com/v1/chat/completions/") == "https://proxy.example.com/v1/chat/completions"

    assert normalize_anthropic_url("https://api.anthropic.com") == "https://api.anthropic.com/v1/messages"
    assert normalize_anthropic_url("https://proxy.example.com/v1") == "https://proxy.example.com/v1/messages"
    assert normalize_anthropic_url("https://proxy.example.com/custom/messages") == "https://proxy.example.com/custom/messages"

    oa_cfg = LLMConfig(
        provider_format="openai",
        base_url="https://custom.llm/v1",
        api_key="sk-test",
        model="custom-model",
        extra_headers={"X-Org": "acme"},
    )
    ep, hdrs, body = build_openai_request(oa_cfg, "sys", "usr")
    assert ep == "https://custom.llm/v1/chat/completions"
    assert hdrs["Authorization"] == "Bearer sk-test"
    assert hdrs["X-Org"] == "acme"
    assert body["messages"][0]["role"] == "system"

    ant_cfg = LLMConfig(
        provider_format="anthropic",
        base_url="https://custom.anthropic.local",
        api_key="ant-key",
        model="claude-custom",
        anthropic_version="2023-06-01",
    )
    ep2, hdrs2, body2 = build_anthropic_request(ant_cfg, "sys", "usr")
    assert ep2 == "https://custom.anthropic.local/v1/messages"
    assert hdrs2["x-api-key"] == "ant-key"
    assert hdrs2["anthropic-version"] == "2023-06-01"
    assert body2["system"] == "sys"
    assert body2["messages"] == [{"role": "user", "content": "usr"}]


def test_extract_json_handles_think_tags_and_fences():
    raw = """<think>planning layout...</think>
```json
{
  "title": "Test",
  "nodes": [{"id": "a", "name": "A", "icon": "user",}],
}
```"""
    parsed = extract_json_object(raw)
    assert parsed["title"] == "Test"
    assert parsed["nodes"][0]["id"] == "a"


@pytest.mark.anyio
async def test_mocked_openai_and_anthropic_calls():
    def oa_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["authorization"] == "Bearer k1"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(SAMPLE_SPEC_DICT)}}]},
        )

    cfg_oa = LLMConfig(
        provider_format="openai",
        base_url="https://mock.local/v1",
        api_key="k1",
        model="m1",
    )
    text_oa, ep_oa = await call_llm_raw(
        cfg_oa, "sys", "usr", transport=httpx.MockTransport(oa_handler)
    )
    assert ep_oa == "https://mock.local/v1/chat/completions"
    assert json.loads(text_oa)["title"] == "Demo Microservice Stack"

    def ant_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/v1/messages")
        assert request.headers["x-api-key"] == "k2"
        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": json.dumps(SAMPLE_SPEC_DICT)}]},
        )

    cfg_ant = LLMConfig(
        provider_format="anthropic",
        base_url="https://mock-ant.local",
        api_key="k2",
        model="claude-test",
    )
    text_ant, ep_ant = await call_llm_raw(
        cfg_ant, "sys", "usr", transport=httpx.MockTransport(ant_handler)
    )
    assert ep_ant == "https://mock-ant.local/v1/messages"
    assert json.loads(text_ant)["title"] == "Demo Microservice Stack"

    def err_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Invalid API key"}})

    with pytest.raises(LLMError, match="401"):
        await call_llm_raw(cfg_oa, "sys", "usr", transport=httpx.MockTransport(err_handler))


@pytest.mark.anyio
async def test_materialize_spec_outputs_all_formats(tmp_path: Path):
    spec = DiagramSpec.model_validate(SAMPLE_SPEC_DICT)
    out_dir = tmp_path / "gen_test"
    rec = await materialize_spec(
        spec,
        out_dir,
        gen_id="gen_test",
        prompt="Test prompt",
        llm_meta={"provider_format": "openai", "model": "test-model", "base_url": "https://mock"},
    )

    expected = [
        "diagram.html",
        "diagram.png",
        "diagram-dark.png",
        "diagram.svg",
        "diagram-dark.svg",
        "diagram.md",
        "spec.json",
    ]
    for fname in expected:
        p = out_dir / fname
        assert p.is_file(), f"Missing {fname}"
        assert p.stat().st_size > 0, f"Empty {fname}"

    html_text = (out_dir / "diagram.html").read_text(encoding="utf-8")
    assert not re.findall(r"%%[A-Za-z0-9_-]+%%", html_text)
    assert "Demo Microservice Stack" in html_text
    assert "made with Horus" in html_text
    assert "made with stack-diagram" not in html_text

    png_bytes = (out_dir / "diagram.png").read_bytes()
    png_dark_bytes = (out_dir / "diagram-dark.png").read_bytes()
    assert png_bytes.startswith(b"\x89PNG")
    assert png_dark_bytes.startswith(b"\x89PNG")

    svg_text = (out_dir / "diagram.svg").read_text(encoding="utf-8")
    svg_dark_text = (out_dir / "diagram-dark.svg").read_text(encoding="utf-8")
    assert svg_text.startswith("<?xml")
    assert "<svg" in svg_text and "API Gateway" in svg_text
    assert "<svg" in svg_dark_text and "Core API" in svg_dark_text

    md_text = (out_dir / "diagram.md").read_text(encoding="utf-8")
    assert "# Demo Microservice Stack" in md_text
    assert "![Demo Microservice Stack (Light)](./diagram.png)" in md_text
    assert "| Web Client |" in md_text
    assert "made with Horus" in md_text
    assert "| browser" not in md_text or "browser app" in md_text
    assert len(rec.files) == 7


def test_fastapi_endpoints_generate_rerender_and_zip(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.pipeline.OUTPUTS_DIR", tmp_path)
    spec = DiagramSpec.model_validate(SAMPLE_SPEC_DICT)

    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        with patch(
            "app.pipeline.generate_diagram_spec",
            new=AsyncMock(return_value=(spec, "https://custom.endpoint/v1/messages")),
        ):
            gen_resp = client.post(
                "/api/generate",
                json={
                    "prompt": "Build a demo microservice stack on AWS",
                    "llm": {
                        "provider_format": "anthropic",
                        "base_url": "https://custom.endpoint",
                        "api_key": "secret-should-not-leak",
                        "model": "claude-custom",
                    },
                },
            )
        assert gen_resp.status_code == 200, gen_resp.text
        data = gen_resp.json()
        gen_id = data["id"]

        # Ensure secret api_key is never persisted in metadata.json
        meta_raw = (tmp_path / gen_id / "metadata.json").read_text(encoding="utf-8")
        assert "secret-should-not-leak" not in meta_raw

        # Verify file downloads & bundle.zip
        for fname in ("diagram.png", "diagram.svg", "diagram.html", "diagram.md"):
            f_resp = client.get(f"/api/generations/{gen_id}/files/{fname}")
            assert f_resp.status_code == 200
            assert len(f_resp.content) > 0

        zip_resp = client.get(f"/api/generations/{gen_id}/bundle.zip")
        assert zip_resp.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            names = set(zf.namelist())
            assert {
                "diagram.html",
                "diagram.png",
                "diagram-dark.png",
                "diagram.svg",
                "diagram-dark.svg",
                "diagram.md",
                "spec.json",
            }.issubset(names)

        # Verify rerender endpoint
        edited = dict(SAMPLE_SPEC_DICT)
        edited["title"] = "Edited Stack Title"
        rr_resp = client.post(
            "/api/rerender",
            json={"spec": edited, "source_generation_id": gen_id},
        )
        assert rr_resp.status_code == 200
        assert rr_resp.json()["title"] == "Edited Stack Title"

        # Cleanup
        del_resp = client.delete(f"/api/generations/{gen_id}")
        assert del_resp.status_code == 200

    shutil.rmtree(tmp_path, ignore_errors=True)


def test_refinement_messages_openai_and_anthropic():
    spec = DiagramSpec.model_validate(SAMPLE_SPEC_DICT)
    history = [
        RevisionEntry(
            generation_id="gen_v1",
            version=1,
            prompt="Initial AWS microservice architecture",
            created_at="2026-12-08T00:00:00Z",
        )
    ]
    turns = build_refinement_messages(spec, history, "Add SQS queue between API and DB", "en")
    assert [t["role"] for t in turns] == ["user", "assistant", "user"]
    assert "Initial AWS microservice architecture" in turns[0]["content"]
    assert '"Demo Microservice Stack"' in turns[1]["content"]
    assert "Add SQS queue between API and DB" in turns[2]["content"]

    oa_cfg = LLMConfig(
        provider_format="openai",
        base_url="https://custom.llm/v1",
        api_key="sk-test",
        model="gpt-4.1-mini",
    )
    _, _, oa_body = build_openai_request(oa_cfg, "REFINE_SYS", messages=turns)
    assert [m["role"] for m in oa_body["messages"]] == ["system", "user", "assistant", "user"]

    ant_cfg = LLMConfig(
        provider_format="anthropic",
        base_url="https://custom.anthropic.local",
        api_key="ant-key",
        model="claude-3-5-sonnet-latest",
    )
    _, _, ant_body = build_anthropic_request(ant_cfg, "REFINE_SYS", messages=turns)
    assert ant_body["system"] == "REFINE_SYS"
    assert [m["role"] for m in ant_body["messages"]] == ["user", "assistant", "user"]


def test_iterative_refine_and_lineage_api(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.pipeline.OUTPUTS_DIR", tmp_path)
    spec_v1 = DiagramSpec.model_validate(SAMPLE_SPEC_DICT)

    spec_v2_dict = json.loads(json.dumps(SAMPLE_SPEC_DICT))
    spec_v2_dict["title"] = "Demo Microservice Stack v2"
    spec_v2_dict["nodes"].append(
        {
            "id": "worker",
            "name": "Async Worker",
            "role": "queue consumer",
            "icon": "ec2",
            "group_id": "app_tier",
            "tile_style": "default",
            "row": 1,
            "col": 0,
        }
    )
    spec_v2_dict["edges"].append(
        {"from": "service", "to": "worker", "label": "SQS", "kind": "dev", "dashed": True}
    )
    spec_v2 = DiagramSpec.model_validate(spec_v2_dict)

    llm_payload = {
        "provider_format": "openai",
        "base_url": "https://custom.llm/v1",
        "api_key": "secret-key",
        "model": "custom-model",
    }

    with TestClient(app) as client:
        # 1. Generate v1
        with patch(
            "app.pipeline.generate_diagram_spec",
            new=AsyncMock(return_value=(spec_v1, "https://custom.llm/v1/chat/completions")),
        ) as mock_gen:
            r1 = client.post(
                "/api/generate",
                json={"prompt": "Create AWS microservice stack", "llm": llm_payload},
            )
            assert r1.status_code == 200, r1.text
            assert mock_gen.await_args.kwargs["parent_spec"] is None
        d1 = r1.json()
        assert d1["version"] == 1
        assert d1["root_id"] == d1["id"]

        # 2. Refine v1 -> v2
        with patch(
            "app.pipeline.generate_diagram_spec",
            new=AsyncMock(return_value=(spec_v2, "https://custom.llm/v1/chat/completions")),
        ) as mock_refine:
            r2 = client.post(
                "/api/generate",
                json={
                    "prompt": "Add Async Worker node connected from Core API",
                    "llm": llm_payload,
                    "parent_generation_id": d1["id"],
                },
            )
            assert r2.status_code == 200, r2.text
            kwargs = mock_refine.await_args.kwargs
            assert kwargs["parent_spec"].title == "Demo Microservice Stack"
            assert len(kwargs["prior_history"]) == 1
            assert kwargs["prior_history"][0].prompt == "Create AWS microservice stack"

        d2 = r2.json()
        assert d2["version"] == 2
        assert d2["parent_id"] == d1["id"]
        assert d2["root_id"] == d1["id"]
        assert len(d2["conversation_history"]) == 2
        assert "Revision History" in d2["markdown"]
        assert len(d2["files"]) == 7

        # 3. Check lineage endpoint
        lin_resp = client.get(f"/api/generations/{d2['id']}/lineage")
        assert lin_resp.status_code == 200
        lin_data = lin_resp.json()
        assert lin_data["root_id"] == d1["id"]
        assert [item["version"] for item in lin_data["items"]] == [1, 2]
        assert [item["id"] for item in lin_data["items"]] == [d1["id"], d2["id"]]

        # 4. Re-render v2 -> v3
        edited = json.loads(json.dumps(spec_v2_dict))
        edited["title"] = "Demo Microservice Stack v3"
        r3 = client.post(
            "/api/rerender",
            json={"spec": edited, "source_generation_id": d2["id"]},
        )
        assert r3.status_code == 200
        d3 = r3.json()
        assert d3["version"] == 3
        assert d3["parent_id"] == d2["id"]
        assert d3["root_id"] == d1["id"]

        # 5. Invalid parent_generation_id -> 404
        r_missing = client.post(
            "/api/generate",
            json={
                "prompt": "Adjust missing diagram",
                "llm": llm_payload,
                "parent_generation_id": "nonexistent_id_123",
            },
        )
        assert r_missing.status_code == 404

    shutil.rmtree(tmp_path, ignore_errors=True)


# 1x1 transparent PNG
TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def test_vision_reference_images_openai_and_anthropic():
    img = ReferenceImage(
        name="sketch.png",
        media_type="image/png",
        data_base64=f"data:image/png;base64,{TINY_PNG_B64}",
    )
    assert img.data_base64 == TINY_PNG_B64

    oa_cfg = LLMConfig(
        provider_format="openai",
        base_url="https://custom.llm/v1",
        api_key="sk-test",
        model="gpt-4o",
    )
    # Without images -> plain string content
    _, _, oa_plain = build_openai_request(oa_cfg, "SYS", "text only")
    assert isinstance(oa_plain["messages"][1]["content"], str)

    # With images -> multimodal content list with text + image_url
    _, _, oa_vis = build_openai_request(oa_cfg, "SYS", "refer to sketch", images=[img])
    oa_blocks = oa_vis["messages"][1]["content"]
    assert isinstance(oa_blocks, list)
    assert oa_blocks[0] == {"type": "text", "text": "refer to sketch"}
    assert oa_blocks[1]["type"] == "image_url"
    assert oa_blocks[1]["image_url"]["url"] == f"data:image/png;base64,{TINY_PNG_B64}"

    # Anthropic format with refine turns + image on final user turn
    ant_cfg = LLMConfig(
        provider_format="anthropic",
        base_url="https://custom.anthropic.local",
        api_key="ant-key",
        model="claude-3-5-sonnet-latest",
    )
    spec = DiagramSpec.model_validate(SAMPLE_SPEC_DICT)
    turns = build_refinement_messages(spec, [], "Add box from sketch", "en", has_images=True)
    _, _, ant_vis = build_anthropic_request(ant_cfg, "REFINE_SYS", messages=turns, images=[img])
    assert [m["role"] for m in ant_vis["messages"]] == ["user", "assistant", "user"]
    last_blocks = ant_vis["messages"][-1]["content"]
    assert isinstance(last_blocks, list)
    assert last_blocks[0]["type"] == "image"
    assert last_blocks[0]["source"]["type"] == "base64"
    assert last_blocks[0]["source"]["media_type"] == "image/png"
    assert last_blocks[0]["source"]["data"] == TINY_PNG_B64
    assert last_blocks[1]["type"] == "text"

    # Empty prompt allowed when reference image is provided; rejected when both empty
    req_ok = GenerateRequest(prompt="", llm=oa_cfg, reference_images=[img])
    assert len(req_ok.reference_images) == 1
    with pytest.raises(ValueError):
        GenerateRequest(prompt="", llm=oa_cfg, reference_images=[])


def test_generate_with_reference_image_api(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.pipeline.OUTPUTS_DIR", tmp_path)
    spec = DiagramSpec.model_validate(SAMPLE_SPEC_DICT)

    with TestClient(app) as client:
        with patch(
            "app.pipeline.generate_diagram_spec",
            new=AsyncMock(return_value=(spec, "https://custom.llm/v1/chat/completions")),
        ) as mock_gen:
            resp = client.post(
                "/api/generate",
                json={
                    "prompt": "",
                    "llm": {
                        "provider_format": "openai",
                        "base_url": "https://custom.llm/v1",
                        "api_key": "sk-test",
                        "model": "gpt-4o",
                    },
                    "reference_images": [
                        {
                            "name": "whiteboard sketch.png",
                            "media_type": "image/png",
                            "data_base64": TINY_PNG_B64,
                        }
                    ],
                },
            )
            assert resp.status_code == 200, resp.text
            passed_refs = mock_gen.await_args.kwargs["reference_images"]
            assert len(passed_refs) == 1
            assert passed_refs[0].name == "whiteboard sketch.png"

        data = resp.json()
        gen_id = data["id"]
        assert len(data["reference_images"]) == 1
        ref_info = data["reference_images"][0]
        assert ref_info["name"] == "01_whiteboard_sketch.png"
        assert data["conversation_history"][0]["reference_names"] == ["01_whiteboard_sketch.png"]
        assert len(data["files"]) == 7

        # Verify metadata.json does NOT embed base64 image blob
        meta_raw = (tmp_path / gen_id / "metadata.json").read_text(encoding="utf-8")
        assert TINY_PNG_B64 not in meta_raw

        # Verify reference image is served over HTTP
        ref_resp = client.get(ref_info["url"])
        assert ref_resp.status_code == 200
        assert ref_resp.headers["content-type"].startswith("image/png")
        assert ref_resp.content.startswith(b"\x89PNG")

    shutil.rmtree(tmp_path, ignore_errors=True)


def test_dynamic_env_reload(tmp_path: Path, monkeypatch):
    from app import config as app_config

    fake_env = tmp_path / ".env"
    fake_env.write_text(
        "LLM_PROVIDER_FORMAT=anthropic\n"
        "LLM_BASE_URL=https://env-proxy.example/anthropic\n"
        "LLM_MODEL=claude-test-v1\n"
        "LLM_API_KEY=env-secret-123\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(app_config, "ENV_FILE", fake_env)
    for k in ("LLM_PROVIDER_FORMAT", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)

    d1 = app_config.get_env_defaults()
    assert d1["provider_format"] == "anthropic"
    assert d1["base_url"] == "https://env-proxy.example/anthropic"
    assert d1["model"] == "claude-test-v1"
    assert d1["has_server_api_key"] is True
    assert app_config.resolve_api_key("", use_server_key=True) == "env-secret-123"

    # Update .env dynamically without restart
    fake_env.write_text(
        "LLM_PROVIDER_FORMAT=openai\n"
        "LLM_BASE_URL=https://updated-proxy.example/v1\n"
        "LLM_MODEL=gpt-updated\n"
        "LLM_API_KEY=env-secret-456\n",
        encoding="utf-8",
    )
    d2 = app_config.get_env_defaults()
    assert d2["provider_format"] == "openai"
    assert d2["base_url"] == "https://updated-proxy.example/v1"
    assert d2["model"] == "gpt-updated"
    assert app_config.resolve_api_key("", use_server_key=True) == "env-secret-456"
