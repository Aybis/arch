"""Custom LLM client supporting OpenAI (/chat/completions) and Anthropic (/v1/messages) formats."""
from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from app.config import resolve_api_key
from app.models import DiagramSpec, IconSpec, LLMConfig, ReferenceImage, RevisionEntry


class LLMError(RuntimeError):
    """Raised when the upstream LLM request fails or returns invalid output."""


SYSTEM_PROMPT = """You are an expert cloud & software architecture diagram designer.
Given a user's system description, produce ONLY a single valid JSON object (no markdown prose outside JSON) matching this schema:

{
  "title": "Concise Diagram Title",
  "kicker": "architecture / horus",
  "lede": "1-2 short sentences describing the system.",
  "lang": "en",
  "show_canvas_legend": true,
  "architecture_summary": "A clear 2-4 sentence architectural overview explaining how components interact.",
  "key_flows": [
    "1. Client sends HTTPS request through Edge/Gateway to backend services.",
    "2. ..."
  ],
  "business_summary": "2-3 plain-language sentences for a NON-technical manager: what this system does for the business and why it is built this way. No jargon.",
  "reasoning": "2-5 sentences: WHY you designed the architecture this way (key trade-offs, grouping and technology choices). When revising/regenerating, explain what changed versus the previous version and why.",
  "flow_reasons": [
    "One entry per key_flows item, SAME ORDER: why the flow works this way (e.g. 'Goes through the gateway so every request is authenticated and rate-limited')."
  ],
  "change_notes": [
    "Short 'what changed -> why' bullet per notable decision (on first generation: key design decisions)."
  ],
  "icons": [
    {"key": "user", "spec": "user:lucide/user"},
    {"key": "nextjs", "spec": "nextjs"},
    {"key": "apigw", "spec": "apigw:aws/api-gateway"},
    {"key": "postgres", "spec": "postgres:postgresql"}
  ],
  "groups": [
    {"id": "aws_cloud", "label": "AWS Cloud", "style": "aws", "icon": "aws", "parent_id": null},
    {"id": "vpc", "label": "Production VPC", "style": "aws vpc", "icon": "vpc", "parent_id": "aws_cloud"}
  ],
  "nodes": [
    {
      "id": "client",
      "name": "Web Client",
      "role": "browser app",
      "icon": "user",
      "group_id": null,
      "tile_style": "default",
      "description": "Plain-language purpose in <= 14 words, understandable by non-technical people.",
      "reason": "One sentence: why this technology/component was chosen here instead of alternatives.",
      "row": 0,
      "col": 0
    }
  ],
  "edges": [
    {
      "from": "client",
      "to": "gateway",
      "label": "HTTPS",
      "kind": "primary",
      "dashed": false
    }
  ]
}

CRITICAL RULES:
1. Return ONLY valid JSON. Do NOT wrap in commentary.
2. Icon specs:
   - Keys must match `[A-Za-z0-9_-]+` (lowercase alphanumeric/underscore/hyphen).
   - Every node's `icon` and every non-null group `icon` MUST appear in `icons`.
   - Use bare slugs for common tech (`nextjs`, `react`, `hono`, `fastapi`, `nodejs`, `python`, `go`, `postgresql`, `redis`, `kafka`, `docker`, `kubernetes`, `cloudflare`, `github`, `vercel`, `openai`, `anthropic`).
   - Use `name:aws/<Service>` for AWS services (e.g. `apigw:aws/api-gateway`, `lambda:aws/lambda`, `ecs:aws/ecs`, `eks:aws/eks`, `s3:aws/s3`, `sqs:aws/sqs`, `rds:aws/rds`, `aws:aws/AWS-Cloud-logo`, `vpc:aws/vpc`).
   - Use `name:gcp/<Product>` for Google Cloud (`run:gcp/cloud-run`, `lb:gcp/load-balancing`, `sql:gcp/cloud-sql`, `gcp:google-cloud`).
   - Use `name:azure/<Service>` for Azure (`app:azure/app-service`, `aks:azure/aks`, `azure:azure/Azure-A`, `vnet:azure/vnet`).
   - Use `name:k8s/<Resource>` for Kubernetes resources (`pod:k8s/pod`, `svc:k8s/service`, `ing:k8s/ingress`, `deploy:k8s/deployment`).
   - Use `name:cncf/<Project>` for CNCF projects (`argo:cncf/argo`, `otel:cncf/opentelemetry`, `prometheus:cncf/prometheus`).
   - Use `name:lucide/<icon>` for generic/abstract concepts (`user:lucide/user`, `globe:lucide/globe`, `clock:lucide/clock`, `webhook:lucide/webhook`, `shield:lucide/shield`, `database:lucide/database`, `server:lucide/server`, `cpu:lucide/cpu`, `bot:lucide/bot`, `layers:lucide/layers`).
3. Group styles:
   - Generic groups: `"ga"` (warm vendor/cloud), `"ga-nested"` (dashed nested), `"gb"` (accent tooling/platform).
   - AWS groups: `"aws"`, `"aws region"`, `"aws az"`, `"aws vpc"`, `"aws public"`, `"aws private"`. Inside AWS groups, service nodes should use `tile_style: "bare"` and generic user/client nodes `tile_style: "bare res"`.
   - GCP groups: `"gcp"`, `"gcp vpc"`, `"gcp region"`, `"gcp subnet"`, `"gcp zone"`.
   - Azure groups: `"azure"`, `"azure rg"`, `"azure region"`, `"azure vnet"`, `"azure subnet"`, `"azure zone"`.
   - Keep nesting <= 2 levels deep.
4. Grid coordinates (`row`, `col`):
   - `row` >= 0, `col` >= 0 (integers).
   - Place primary user/client flow left-to-right across columns (0..4) and secondary/storage/async layers on rows below (row 1, 2...).
   - Nodes sharing the same `group_id` MUST occupy a contiguous rectangular block of `(row, col)` so group boxes never overlap unrelated nodes!
   - No two nodes may share the same `(row, col)`.
5. Node roles should be concise lowercase phrases (2-4 words, e.g. `"http api"`, `"vector store"`, `"event queue"`).
6. Edge `kind`: `"primary"` (main user/request flow), `"internal"` (internal service/db calls), `"dev"` (CI/CD/deploy/config, usually `dashed: true`), `"aws"` (inside AWS groups). Keep edge labels to 1-3 short words.
7. Write `architecture_summary`, `key_flows`, `reasoning` and `change_notes` in the same language as the user's prompt (or `lang` if specified).
9. EVERY node MUST have a plain-language `description` and a `reason` (why chosen), and `flow_reasons` MUST have one reason per `key_flows` item. Also, and `business_summary` must avoid jargon (explain acronyms).
8. ALWAYS fill `reasoning` and `change_notes` honestly; they are shown to the user next to the diagram so they can understand your thinking.
"""

REFINE_SYSTEM_PROMPT = SYSTEM_PROMPT + """

ITERATIVE REFINEMENT RULES:
8b. `reasoning` and `change_notes` MUST describe only the differences from the CURRENT DiagramSpec and why you made each one (e.g. "Added Redis cache -> reduce DB read latency").
8. The assistant message in the conversation contains the CURRENT DiagramSpec JSON that the user is refining.
9. Preserve all unaffected nodes, groups, icons, IDs, coordinates (`row`, `col`), and edges from the current DiagramSpec JSON unless the user explicitly asks to change, move, rename, or remove them.
10. Apply ONLY the user's requested additions, removals, or adjustments, keeping `(row, col)` collision-free and keeping group members in contiguous rectangular blocks.
11. Return the COMPLETE updated JSON object (not a partial diff).
"""


def _resolve_turns(
    user_prompt: str | None = None,
    messages: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    if messages is not None:
        return [{"role": m["role"], "content": m["content"]} for m in messages]
    if user_prompt is not None:
        return [{"role": "user", "content": user_prompt}]
    raise LLMError("Either user_prompt or messages must be provided.")


def _validate_anthropic_turns(turns: list[dict[str, str]]) -> list[dict[str, str]]:
    if not turns or turns[0]["role"] != "user" or turns[-1]["role"] != "user":
        raise LLMError("Anthropic messages must start and end with role 'user'.")
    for i in range(1, len(turns)):
        if turns[i]["role"] == turns[i - 1]["role"]:
            raise LLMError("Anthropic messages must strictly alternate user/assistant roles.")
    return turns


def normalize_openai_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if not url:
        raise LLMError("Base URL cannot be empty.")
    if url.endswith("/chat/completions"):
        return url
    return f"{url}/chat/completions"


def normalize_anthropic_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if not url:
        raise LLMError("Base URL cannot be empty.")
    if url.endswith("/messages"):
        return url
    if url.endswith("/v1"):
        return f"{url}/messages"
    return f"{url}/v1/messages"


def _attach_openai_images(
    turns: list[dict[str, Any]], images: list[ReferenceImage] | None
) -> list[dict[str, Any]]:
    if not images:
        return turns
    out = [dict(t) for t in turns]
    last_text = str(out[-1]["content"])
    content_blocks: list[dict[str, Any]] = [{"type": "text", "text": last_text}]
    for img in images:
        content_blocks.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{img.media_type};base64,{img.data_base64}"},
            }
        )
    out[-1]["content"] = content_blocks
    return out


def _attach_anthropic_images(
    turns: list[dict[str, Any]], images: list[ReferenceImage] | None
) -> list[dict[str, Any]]:
    if not images:
        return turns
    out = [dict(t) for t in turns]
    last_text = str(out[-1]["content"])
    content_blocks: list[dict[str, Any]] = []
    for img in images:
        content_blocks.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img.media_type,
                    "data": img.data_base64,
                },
            }
        )
    content_blocks.append({"type": "text", "text": last_text})
    out[-1]["content"] = content_blocks
    return out


def build_openai_request(
    llm: LLMConfig,
    system_prompt: str,
    user_prompt: str | None = None,
    *,
    messages: list[dict[str, str]] | None = None,
    images: list[ReferenceImage] | None = None,
    max_tokens: int | None = None,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    endpoint = normalize_openai_url(llm.base_url)
    api_key = resolve_api_key(llm.api_key, llm.use_server_key)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    for k, v in llm.extra_headers.items():
        if k.strip():
            headers[k.strip()] = v

    turns: list[dict[str, Any]] = _attach_openai_images(
        _resolve_turns(user_prompt, messages), images
    )
    payload: dict[str, Any] = {
        "model": llm.model,
        "messages": [{"role": "system", "content": system_prompt}, *turns],
        "temperature": llm.temperature,
        "max_tokens": max_tokens or llm.max_tokens,
    }
    return endpoint, headers, payload


def build_anthropic_request(
    llm: LLMConfig,
    system_prompt: str,
    user_prompt: str | None = None,
    *,
    messages: list[dict[str, str]] | None = None,
    images: list[ReferenceImage] | None = None,
    max_tokens: int | None = None,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    endpoint = normalize_anthropic_url(llm.base_url)
    api_key = resolve_api_key(llm.api_key, llm.use_server_key)
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "anthropic-version": llm.anthropic_version or "2023-06-01",
    }
    if api_key:
        headers["x-api-key"] = api_key
    for k, v in llm.extra_headers.items():
        if k.strip():
            headers[k.strip()] = v

    validated = _validate_anthropic_turns(_resolve_turns(user_prompt, messages))
    turns: list[dict[str, Any]] = _attach_anthropic_images(validated, images)
    payload: dict[str, Any] = {
        "model": llm.model,
        "max_tokens": max_tokens or llm.max_tokens,
        "temperature": llm.temperature,
        "system": system_prompt,
        "messages": turns,
    }
    return endpoint, headers, payload


def _extract_error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])
            if isinstance(err, str):
                return err
            if body.get("message"):
                return str(body["message"])
    except Exception:
        pass
    text = resp.text.strip()
    return text[:400] if text else f"HTTP {resp.status_code}"


def parse_openai_response(body: dict[str, Any]) -> str:
    choices = body.get("choices")
    if not choices or not isinstance(choices, list):
        raise LLMError("OpenAI response missing 'choices'.")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return "".join(parts)
    raise LLMError("OpenAI response message had empty or unsupported content.")


def parse_anthropic_response(body: dict[str, Any]) -> str:
    blocks = body.get("content")
    if not blocks or not isinstance(blocks, list):
        raise LLMError("Anthropic response missing 'content' blocks.")
    parts = []
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
    text = "".join(parts).strip()
    if not text:
        raise LLMError("Anthropic response contained no text blocks.")
    return text


async def call_llm_raw(
    llm: LLMConfig,
    system_prompt: str,
    user_prompt: str | None = None,
    *,
    messages: list[dict[str, str]] | None = None,
    images: list[ReferenceImage] | None = None,
    max_tokens: int | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str, str]:
    """Send a completion request to either OpenAI or Anthropic format endpoint."""
    if llm.provider_format == "anthropic":
        endpoint, headers, payload = build_anthropic_request(
            llm,
            system_prompt,
            user_prompt,
            messages=messages,
            images=images,
            max_tokens=max_tokens,
        )
    else:
        endpoint, headers, payload = build_openai_request(
            llm,
            system_prompt,
            user_prompt,
            messages=messages,
            images=images,
            max_tokens=max_tokens,
        )

    async with httpx.AsyncClient(timeout=llm.timeout_seconds, transport=transport) as client:
        try:
            resp = await client.post(endpoint, headers=headers, json=payload)
        except httpx.RequestError as exc:
            raise LLMError(f"Failed to connect to {endpoint}: {exc}") from exc

    if resp.status_code >= 400:
        msg = _extract_error_message(resp)
        raise LLMError(f"LLM API error ({resp.status_code}) at {endpoint}: {msg}")

    try:
        body = resp.json()
    except ValueError as exc:
        raise LLMError(f"LLM endpoint returned non-JSON response from {endpoint}.") from exc

    if llm.provider_format == "anthropic":
        return parse_anthropic_response(body), endpoint
    return parse_openai_response(body), endpoint


async def test_llm_connection(
    llm: LLMConfig, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    """Send a minimal probe to verify endpoint, credentials, and model."""
    t0 = time.perf_counter()
    reply, endpoint = await call_llm_raw(
        llm,
        "You are a health check responder.",
        "Reply with OK only.",
        max_tokens=16,
        transport=transport,
    )
    latency_ms = round((time.perf_counter() - t0) * 1000)
    return {
        "ok": True,
        "provider_format": llm.provider_format,
        "model": llm.model,
        "endpoint": endpoint,
        "latency_ms": latency_ms,
        "reply": reply.strip()[:120],
    }


def _strip_think_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()


def extract_json_object(raw: str) -> dict[str, Any]:
    """Extract a JSON object from raw LLM output, handling think tags and code fences."""
    cleaned = _strip_think_tags(raw)

    fence_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    candidate = fence_match.group(1).strip() if fence_match else cleaned

    if not candidate.startswith("{"):
        first = candidate.find("{")
        last = candidate.rfind("}")
        if first != -1 and last != -1 and last > first:
            candidate = candidate[first : last + 1]

    for attempt in (candidate, re.sub(r",(\s*[}\]])", r"\1", candidate)):
        try:
            data = json.loads(attempt)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            continue

    raise LLMError("LLM output did not contain a valid JSON diagram specification.")


def _sanitize_key(key: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", key.strip()).strip("_")
    return safe or "icon"


def normalize_diagram_spec(
    raw_dict: dict[str, Any],
    *,
    title_override: str | None = None,
    lang: str | None = None,
    show_canvas_legend: bool | None = None,
) -> DiagramSpec:
    """Normalize and validate an LLM-produced diagram dict into a DiagramSpec."""
    data = dict(raw_dict)

    if title_override and title_override.strip():
        data["title"] = title_override.strip()
    if lang and lang.strip():
        data["lang"] = lang.strip()
    if show_canvas_legend is not None:
        data["show_canvas_legend"] = show_canvas_legend

    # Normalize edge keys ("source" vs "from", "target" vs "to")
    norm_edges = []
    for edge in data.get("edges", []) or []:
        if not isinstance(edge, dict):
            continue
        e = dict(edge)
        if "from" not in e and "source" in e:
            e["from"] = e.pop("source")
        if "to" not in e and "target" in e:
            e["to"] = e.pop("target")
        norm_edges.append(e)
    data["edges"] = norm_edges

    spec = DiagramSpec.model_validate(data)

    # Ensure icon keys are valid and every node/group icon key exists in spec.icons
    existing_icons: dict[str, IconSpec] = {}
    for ic in spec.icons:
        skey = _sanitize_key(ic.key)
        spec_val = ic.spec
        if ":" in spec_val:
            prefix, rest = spec_val.split(":", 1)
            spec_val = f"{_sanitize_key(prefix)}:{rest}"
        elif "=" in spec_val:
            prefix, rest = spec_val.split("=", 1)
            spec_val = f"{_sanitize_key(prefix)}={rest}"
        existing_icons[skey] = IconSpec(key=skey, spec=spec_val)

    for node in spec.nodes:
        node.icon = _sanitize_key(node.icon)
        if node.icon not in existing_icons:
            existing_icons[node.icon] = IconSpec(key=node.icon, spec=node.icon)

    for grp in spec.groups:
        if grp.icon:
            grp.icon = _sanitize_key(grp.icon)
            if grp.icon not in existing_icons:
                existing_icons[grp.icon] = IconSpec(key=grp.icon, spec=grp.icon)

    spec.icons = list(existing_icons.values())
    return spec


def build_refinement_messages(
    parent_spec: DiagramSpec,
    prior_history: list[RevisionEntry],
    adjustment_prompt: str,
    lang: str,
    has_images: bool = False,
) -> list[dict[str, str]]:
    """Build strictly alternating user -> assistant -> user turns for iterative diagram edits."""
    if prior_history:
        recap_lines = [
            f"- v{entry.version}: {entry.prompt}" for entry in prior_history
        ]
        prior_context = (
            "Earlier diagram requests in this session:\n"
            + "\n".join(recap_lines)
            + "\n\nPlease produce the DiagramSpec JSON for this architecture."
        )
    else:
        prior_context = (
            f"Create the DiagramSpec JSON for '{parent_spec.title}'."
        )

    effective_adjustment = adjustment_prompt.strip() or (
        "Update the diagram based on the attached reference image(s)."
    )
    vision_note = (
        "\nInspect the attached reference image(s) carefully for every component, group/boundary, arrow, and label, and incorporate them accurately."
        if has_images
        else ""
    )

    current_json = parent_spec.model_dump_json(indent=2, by_alias=True)
    followup = (
        f"Target diagram language: {lang}\n"
        "Update the existing DiagramSpec JSON above with the following adjustments, "
        "preserving all unaffected nodes, groups, icons, coordinates, and edges:\n"
        f"{effective_adjustment}{vision_note}\n\n"
        "Return ONLY the complete updated JSON object."
    )
    return [
        {"role": "user", "content": prior_context},
        {"role": "assistant", "content": current_json},
        {"role": "user", "content": followup},
    ]


REGENERATE_NOTE = """

REGENERATION:
A previous attempt for this same request is shown below as JSON. Re-think the architecture independently and produce an improved or meaningfully different variant (better grouping, layout, missing components, clearer flows). Do not just copy it. In `reasoning` and `change_notes`, explain what you changed compared with the previous attempt and why.

PREVIOUS ATTEMPT:
"""


async def generate_diagram_spec(
    prompt: str,
    llm: LLMConfig,
    *,
    title_override: str | None = None,
    lang: str = "en",
    show_canvas_legend: bool = True,
    parent_spec: DiagramSpec | None = None,
    prior_history: list[RevisionEntry] | None = None,
    reference_images: list[ReferenceImage] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    regenerate_from: DiagramSpec | None = None,
) -> tuple[DiagramSpec, str]:
    """Generate a validated DiagramSpec from natural language and/or reference images."""
    has_images = bool(reference_images)
    async def _call(extra: str = "") -> tuple[str, str]:
        if parent_spec is not None:
            turns = build_refinement_messages(
                parent_spec,
                prior_history or [],
                prompt,
                lang,
                has_images=has_images,
            )
            raw, endpoint = await call_llm_raw(
                llm,
                REFINE_SYSTEM_PROMPT + extra,
                messages=turns,
                images=reference_images,
                transport=transport,
            )
        else:
            effective_prompt = prompt.strip() or (
                "Recreate and formalize the architecture diagram shown in the attached reference image(s)."
            )
            vision_note = (
                "\n\nREFERENCE IMAGE INSTRUCTIONS:\n"
                "Inspect the attached reference image(s) carefully. Extract every technology/component, "
                "cloud/vendor boundary (groups), directional connections (edges + labels), and relative grid positions (row, col), "
                "mapping each service to the matching stack-diagram icon spec."
                if has_images
                else ""
            )
            user_msg = (
                f"Target diagram language: {lang}\n"
                f"System / Architecture request:\n{effective_prompt}{vision_note}\n\n"
                "Return ONLY the JSON object."
            )
            system_prompt = SYSTEM_PROMPT
            if regenerate_from is not None:
                system_prompt = (
                    SYSTEM_PROMPT
                    + REGENERATE_NOTE
                    + regenerate_from.model_dump_json(indent=2, by_alias=True)
                )
            raw, endpoint = await call_llm_raw(
                llm,
                system_prompt + extra,
                user_msg,
                images=reference_images,
                transport=transport,
            )
        return raw, endpoint

    retry_hint = (
        "\n\nIMPORTANT: Your previous reply was not valid/complete JSON. Reply with ONE compact, "
        "complete JSON object only (no prose, no code fences). Keep `reasoning` to 2-3 sentences and "
        "`change_notes` to at most 5 short items."
    )
    last_err: LLMError | None = None
    raw_dict = None
    endpoint = ""
    for attempt in range(3):
        raw, endpoint = await _call(retry_hint if attempt else "")
        try:
            raw_dict = extract_json_object(raw)
            break
        except LLMError as exc:
            last_err = exc
    if raw_dict is None:
        raise LLMError(
            f"{last_err} (tried 3 times; the model may be truncating output - raise Max tokens or try another model)"
        )
    spec = normalize_diagram_spec(
        raw_dict,
        title_override=title_override,
        lang=lang,
        show_canvas_legend=show_canvas_legend,
    )
    return spec, endpoint


EXPLAIN_SYSTEM_PROMPT = """You are a senior solution architect explaining an existing architecture diagram to NON-technical managers.
You receive the diagram as JSON (and optionally the previous version plus a change list). Do NOT change the architecture.
Return ONLY one JSON object:
{
  "business_summary": "2-3 plain sentences: what it does for the business and why it is built this way. No jargon.",
  "reasoning": "3-6 sentences: WHY the architecture is designed this way (trade-offs, why these boundaries/technologies). If a previous version is given, also explain what changed and why.",
  "change_notes": ["'what changed/was decided -> why' bullets (max 6)"],
  "flow_reasons": ["one reason per key_flows item, SAME ORDER and COUNT, saying why the flow goes that way"],
  "node_descriptions": {"<node id>": "<= 14 words, plain language, what it does"},
  "node_reasons": {"<node id>": "one sentence: why this component/technology was chosen here"}
}
Write in the language given by `lang` of the diagram. Be concrete and honest; do not invent components that are not in the diagram."""


async def explain_diagram_spec(
    spec: DiagramSpec,
    llm: LLMConfig,
    *,
    parent_spec: DiagramSpec | None = None,
    diff_text: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Ask the LLM to explain an existing spec (reasons, plain-language text) without altering it."""
    parts = [
        f"lang: {spec.lang}",
        "CURRENT DIAGRAM JSON:",
        spec.model_dump_json(indent=1, by_alias=True, exclude={"icons"}),
    ]
    if parent_spec is not None:
        parts += [
            "PREVIOUS VERSION JSON:",
            parent_spec.model_dump_json(indent=1, by_alias=True, exclude={"icons"}),
            f"CHANGES DETECTED:\n{diff_text}",
        ]
    parts.append("Return ONLY the JSON object.")
    last: LLMError | None = None
    for attempt in range(3):
        extra = "" if attempt == 0 else "\nReply with ONE complete compact JSON object only, no prose, no fences."
        raw, _ = await call_llm_raw(llm, EXPLAIN_SYSTEM_PROMPT + extra, "\n".join(parts), transport=transport)
        try:
            return extract_json_object(raw)
        except LLMError as exc:
            last = exc
    raise LLMError(f"{last} (explanation failed after 3 tries)")
