"""FastAPI server for the stack-diagram studio."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import FONTS_DIR, STATIC_DIR, get_env_defaults
from app.llm_client import LLMError, test_llm_connection
from app.models import ExplainRequest, GenerateRequest, GenerationRecord, RerenderRequest, TestLLMRequest
from app.pipeline import (
    build_zip_bytes,
    compare_generations,
    delete_generation,
    get_generation,
    get_generation_file,
    get_generation_lineage,
    get_generation_reference,
    list_generations,
    run_explain,
    run_generation,
    run_rerender,
)
from app.renderer import find_chromium_executable

app = FastAPI(
    title="Horus — Architecture Diagram Studio",
    version="0.1.0",
    description="Generate stack diagrams using custom OpenAI or Anthropic format LLM providers with PNG, SVG, HTML, and Markdown outputs.",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/fonts", StaticFiles(directory=str(FONTS_DIR)), name="fonts")


@app.get("/", include_in_schema=False)
async def serve_index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    try:
        import playwright  # noqa: F401
        pw_installed = True
    except ImportError:
        pw_installed = False

    return {
        "status": "ok",
        "playwright_installed": pw_installed,
        "chromium_fallback_path": find_chromium_executable(),
    }


@app.get("/api/config/defaults")
async def config_defaults():
    return get_env_defaults()


@app.post("/api/llm/test")
async def llm_test(req: TestLLMRequest):
    try:
        return await test_llm_connection(req.llm)
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc


@app.post("/api/generate", response_model=GenerationRecord)
async def generate(req: GenerateRequest):
    try:
        return await run_generation(req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Generation failed: {exc}") from exc


@app.post("/api/rerender", response_model=GenerationRecord)
async def rerender(req: RerenderRequest):
    try:
        return await run_rerender(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Re-render failed: {exc}") from exc


@app.get("/api/generations")
async def get_generations():
    return {"items": list_generations()}


@app.get("/api/generations/compare")
async def compare_generations_endpoint(
    base: str = Query(..., min_length=1),
    target: str = Query(..., min_length=1),
):
    try:
        return compare_generations(base, target)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/generations/{gen_id}", response_model=GenerationRecord)
async def get_generation_detail(gen_id: str):
    try:
        return get_generation(gen_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/generations/{gen_id}/explain", response_model=GenerationRecord)
async def explain_generation(gen_id: str, req: ExplainRequest):
    try:
        return await run_explain(gen_id, req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Explain failed: {exc}") from exc


@app.get("/api/generations/{gen_id}/lineage")
async def get_generation_lineage_endpoint(gen_id: str):
    try:
        root_id, items = get_generation_lineage(gen_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"root_id": root_id, "items": items}


@app.get("/api/generations/{gen_id}/files/{filename}")
async def get_generation_file_endpoint(
    gen_id: str,
    filename: str,
    download: int = Query(default=0),
):
    try:
        file_path, media_type = get_generation_file(gen_id, filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return FileResponse(path=str(file_path), media_type=media_type, headers=headers)


@app.get("/api/generations/{gen_id}/references/{ref_name}")
async def get_generation_reference_endpoint(gen_id: str, ref_name: str):
    try:
        ref_path, media_type = get_generation_reference(gen_id, ref_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path=str(ref_path), media_type=media_type)


@app.get("/api/generations/{gen_id}/bundle.zip")
async def download_bundle_zip(gen_id: str):
    try:
        zip_bytes = build_zip_bytes(gen_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{gen_id}.zip"'},
    )


@app.delete("/api/generations/{gen_id}")
async def remove_generation(gen_id: str):
    try:
        delete_generation(gen_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": gen_id}
