const PRESETS = {
  custom_openai: {
    provider_format: "openai",
    base_url: "https://api.openai.com/v1",
    model: "gpt-4.1-mini",
  },
  openai: {
    provider_format: "openai",
    base_url: "https://api.openai.com/v1",
    model: "gpt-4.1-mini",
  },
  openrouter: {
    provider_format: "openai",
    base_url: "https://openrouter.ai/api/v1",
    model: "anthropic/claude-3.5-sonnet",
  },
  ollama: {
    provider_format: "openai",
    base_url: "http://localhost:11434/v1",
    model: "qwen2.5-coder:14b",
  },
  anthropic: {
    provider_format: "anthropic",
    base_url: "https://api.anthropic.com",
    model: "claude-3-5-sonnet-latest",
  },
  custom_anthropic: {
    provider_format: "anthropic",
    base_url: "https://api.anthropic.com",
    model: "claude-3-5-sonnet-latest",
  },
};

const EXAMPLES = {
  saas: "Modern Next.js SaaS application hosted on Vercel talking to a Hono API on Cloudflare Workers, authenticated with Better Auth, storing transactional data in PostgreSQL (Neon) and caching sessions in Upstash Redis, with GitHub Actions CI/CD deploying via Terraform.",
  aws: "AWS production architecture: Users connect through Amazon CloudFront and WAF to an Application Load Balancer in Public Subnets inside an AWS VPC, routing to Amazon ECS Fargate microservices in Private Subnets, pushing async jobs to Amazon SQS consumed by AWS Lambda workers, and persisting state in Amazon RDS PostgreSQL and Amazon S3.",
  rag: "Enterprise AI RAG pipeline: Web client sends queries through Kong API Gateway to a FastAPI orchestrator calling a custom LLM Gateway (OpenAI & Anthropic), retrieving embeddings from Qdrant vector database and Redis semantic cache, with ingestion workers fed by Apache Kafka.",
};

const STORAGE_PROFILES_KEY = "wsd_llm_profiles_v1";
const STORAGE_LAST_CFG_KEY = "wsd_llm_last_cfg_v1";
const STORAGE_ENV_FP_KEY = "wsd_env_fingerprint_v1";
const MAX_REF_IMAGES = 4;
const ALLOWED_IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);

const state = {
  providerFormat: "openai",
  currentRecord: null,
  refineParent: null,
  lineageItems: [],
  referenceImages: [],
  compareTheme: "light",
  previewDark: false,
  mdRawMode: false,
  svgLightText: "",
  svgDarkText: "",
  loadingTimerId: null,
  loadingStageTimers: [],
  activeAbortController: null,
};

const $ = (id) => document.getElementById(id);

function setProviderFormat(fmt) {
  state.providerFormat = fmt === "anthropic" ? "anthropic" : "openai";
  document.querySelectorAll(".seg-btn[data-format]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.format === state.providerFormat);
  });
  $("formatPill").textContent = state.providerFormat === "anthropic" ? "Anthropic" : "OpenAI";
  $("endpointHint").textContent =
    state.providerFormat === "anthropic"
      ? "POST .../v1/messages (x-api-key + anthropic-version)"
      : "POST .../chat/completions (Bearer token)";
  $("anthropicVersionField").style.display = state.providerFormat === "anthropic" ? "block" : "none";
}

function setRefineMode(record) {
  state.refineParent = record || null;
  const banner = $("refineBanner");
  const newBtn = $("newDiagramBtn");
  const freshEx = $("freshExamplesRow");
  const refineEx = $("refineExamplesRow");
  const genBtn = $("generateBtn");
  const promptEl = $("promptInput");

  if (state.refineParent) {
    const v = state.refineParent.version || 1;
    $("refineVersionBadge").textContent = `v${v}`;
    $("refineBannerText").textContent =
      `Refining "${state.refineParent.title}" (v${v}) — model keeps this diagram in memory and applies your adjustments.`;
    banner.classList.remove("hidden");
    newBtn.classList.remove("hidden");
    freshEx.classList.add("hidden");
    refineEx.classList.remove("hidden");
    genBtn.textContent = `Regenerate with adjustments (v${v + 1})`;
    promptEl.placeholder =
      "Describe adjustments to the current diagram — paste (⌘V) or drop images directly here...";
  } else {
    banner.classList.add("hidden");
    newBtn.classList.add("hidden");
    freshEx.classList.remove("hidden");
    refineEx.classList.add("hidden");
    $("useEditedSpecChk").checked = false;
    genBtn.textContent = "Generate all outputs";
    promptEl.placeholder =
      "Describe your architecture or adjustments — paste (⌘V) or drop images directly here...";
  }
  updateRefineThisButton();
}

function updateRefineThisButton() {
  const btn = $("refineThisBtn");
  if (!btn) return;
  const show =
    state.currentRecord &&
    (!state.refineParent || state.refineParent.id !== state.currentRecord.id);
  btn.classList.toggle("hidden", !show);
}

function envFingerprint(defaults) {
  return [
    defaults.provider_format || "",
    defaults.base_url || "",
    defaults.model || "",
    defaults.anthropic_version || "",
    defaults.temperature ?? "",
    defaults.max_tokens ?? "",
    defaults.has_server_api_key ? "1" : "0",
  ].join("|");
}

function formatApiError(body, fallback) {
  if (!body || typeof body !== "object") return fallback;
  const d = body.detail;
  if (typeof d === "string" && d.trim()) return d;
  if (Array.isArray(d)) {
    const parts = d.map((item) => {
      if (typeof item === "string") return item;
      if (item && typeof item === "object") {
        const loc = Array.isArray(item.loc)
          ? item.loc.filter((x) => x !== "body").join(".")
          : "";
        return loc ? `${loc}: ${item.msg || JSON.stringify(item)}` : item.msg || JSON.stringify(item);
      }
      return String(item);
    });
    if (parts.length > 0) return parts.join(" | ");
  }
  if (d && typeof d === "object") {
    return d.message || JSON.stringify(d);
  }
  return body.message || fallback;
}

function getLLMConfigFromForm({ requireFields = true } = {}) {
  const baseUrl = $("baseUrlInput").value.trim();
  const model = $("modelInput").value.trim();
  if (requireFields) {
    if (!baseUrl) {
      throw new Error("Base URL is required (click 'Load .env' or enter your endpoint URL).");
    }
    if (!model) {
      throw new Error("Model name is required.");
    }
  }
  let extraHeaders = {};
  const rawHeaders = $("extraHeadersInput").value.trim();
  if (rawHeaders) {
    try {
      extraHeaders = JSON.parse(rawHeaders);
    } catch {
      throw new Error("Extra Headers must be a valid JSON object.");
    }
  }
  return {
    provider_format: state.providerFormat,
    base_url: baseUrl,
    api_key: $("apiKeyInput").value,
    use_server_key: $("useServerKeyChk").checked,
    model,
    temperature: parseFloat($("tempInput").value || "0.2"),
    max_tokens: parseInt($("maxTokensInput").value || "8192", 10),
    anthropic_version: $("anthropicVersionInput").value.trim() || "2023-06-01",
    extra_headers: extraHeaders,
    timeout_seconds: 120,
  };
}

function applyLLMConfigToForm(cfg) {
  if (!cfg) return;
  if (cfg.provider_format) {
    setProviderFormat(cfg.provider_format);
    const presetSel = $("presetSelect");
    if (presetSel) {
      presetSel.value =
        cfg.provider_format === "anthropic" ? "custom_anthropic" : "custom_openai";
    }
  }
  if (cfg.base_url !== undefined) $("baseUrlInput").value = cfg.base_url;
  if (cfg.model !== undefined) $("modelInput").value = cfg.model;
  if (cfg.api_key !== undefined) $("apiKeyInput").value = cfg.api_key;
  if (cfg.use_server_key !== undefined) $("useServerKeyChk").checked = !!cfg.use_server_key;
  if (cfg.temperature !== undefined) $("tempInput").value = cfg.temperature;
  if (cfg.max_tokens !== undefined) $("maxTokensInput").value = cfg.max_tokens;
  if (cfg.anthropic_version !== undefined) $("anthropicVersionInput").value = cfg.anthropic_version;
  if (cfg.extra_headers) {
    $("extraHeadersInput").value =
      Object.keys(cfg.extra_headers).length > 0 ? JSON.stringify(cfg.extra_headers) : "";
  }
}

function persistLastConfig() {
  try {
    const cfg = getLLMConfigFromForm({ requireFields: false });
    const safeCfg = { ...cfg, api_key: "" };
    localStorage.setItem(STORAGE_LAST_CFG_KEY, JSON.stringify(safeCfg));
  } catch {
    // ignore invalid intermediate JSON
  }
}

function loadProfiles() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_PROFILES_KEY) || "[]");
  } catch {
    return [];
  }
}

function renderProfiles() {
  const list = $("profilesList");
  const profiles = loadProfiles();
  list.innerHTML = "";
  if (profiles.length === 0) {
    list.innerHTML = '<span class="type-caption">No saved profiles yet.</span>';
    return;
  }
  profiles.forEach((p, idx) => {
    const chip = document.createElement("span");
    chip.className = "profile-chip";
    const loadBtn = document.createElement("button");
    loadBtn.type = "button";
    loadBtn.textContent = `${p.name} (${p.config.provider_format})`;
    loadBtn.onclick = () => applyLLMConfigToForm(p.config);
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "del-x";
    delBtn.textContent = "×";
    delBtn.title = "Delete profile";
    delBtn.onclick = () => {
      const next = loadProfiles().filter((_, i) => i !== idx);
      localStorage.setItem(STORAGE_PROFILES_KEY, JSON.stringify(next));
      renderProfiles();
    };
    chip.append(loadBtn, delBtn);
    list.appendChild(chip);
  });
}

function setButtonLoading(btn, isLoading, loadingText) {
  if (!btn) return;
  if (isLoading) {
    if (!btn.dataset.origHtml) {
      btn.dataset.origHtml = btn.innerHTML;
    }
    btn.disabled = true;
    btn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span><span>${escapeHtml(loadingText)}</span>`;
  } else {
    btn.disabled = false;
    if (btn.dataset.origHtml) {
      btn.innerHTML = btn.dataset.origHtml;
      delete btn.dataset.origHtml;
    }
  }
}

function setLoadingStep(activeStep) {
  document.querySelectorAll("#loadingSteps .loading-step").forEach((el) => {
    const stepNum = parseInt(el.dataset.step || "0", 10);
    el.classList.toggle("is-done", stepNum < activeStep);
    el.classList.toggle("is-active", stepNum === activeStep);
  });
  const sub = $("loadingSubtitle");
  if (!sub) return;
  if (activeStep === 1) sub.textContent = "Calling LLM and building DiagramSpec JSON…";
  else if (activeStep === 2) sub.textContent = "Resolving tech icons & computing orthogonal layout…";
  else sub.textContent = "Rendering PNG (light/dark), vector SVG, HTML & Markdown…";
}

function startLoadingTracker({ title, mode = "generate", abortController = null }) {
  stopLoadingTracker();
  const panel = $("loadingPanel");
  const timerEl = $("loadingTimer");
  const cancelBtn = $("cancelGenerateBtn");
  const overlay = $("resultsLoadingOverlay");
  const resultsSec = $("resultsSection");

  state.activeAbortController = abortController;
  $("loadingTitle").textContent = title;
  timerEl.textContent = "0.0s";
  panel.classList.remove("hidden");

  if (cancelBtn) {
    cancelBtn.classList.toggle("hidden", !abortController);
    cancelBtn.onclick = () => {
      if (state.activeAbortController) {
        state.activeAbortController.abort();
      }
    };
  }

  if (overlay && resultsSec && !resultsSec.classList.contains("hidden")) {
    $("resultsOverlayText").textContent = title;
    overlay.classList.remove("hidden");
  }

  if (mode === "rerender") {
    setLoadingStep(2);
    state.loadingStageTimers.push(setTimeout(() => setLoadingStep(3), 1200));
  } else {
    setLoadingStep(1);
    state.loadingStageTimers.push(setTimeout(() => setLoadingStep(2), 3500));
    state.loadingStageTimers.push(setTimeout(() => setLoadingStep(3), 8000));
  }

  const startedAt = performance.now();
  state.loadingTimerId = setInterval(() => {
    const elapsed = ((performance.now() - startedAt) / 1000).toFixed(1);
    timerEl.textContent = `${elapsed}s`;
  }, 100);
}

function stopLoadingTracker() {
  if (state.loadingTimerId) {
    clearInterval(state.loadingTimerId);
    state.loadingTimerId = null;
  }
  while (state.loadingStageTimers.length > 0) {
    clearTimeout(state.loadingStageTimers.pop());
  }
  state.activeAbortController = null;
  const panel = $("loadingPanel");
  if (panel) panel.classList.add("hidden");
  const overlay = $("resultsLoadingOverlay");
  if (overlay) overlay.classList.add("hidden");
}

function showStatus(el, msg, kind = "info") {
  el.textContent = msg;
  el.className = `status-msg ${kind}`;
  el.classList.remove("hidden");
}

function hideStatus(el) {
  el.classList.add("hidden");
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderSimpleMarkdown(md, genId) {
  const lines = md.split("\n");
  let html = "";
  let inList = false;
  let inTable = false;
  let tableHeaderDone = false;

  const closeBlocks = () => {
    if (inList) {
      html += "</ul>";
      inList = false;
    }
    if (inTable) {
      html += "</tbody></table>";
      inTable = false;
      tableHeaderDone = false;
    }
  };

  const inlineFormat = (text) => {
    let s = escapeHtml(text);
    s = s.replace(/!\[([^\]]*)\]\(\.\/([^)]+)\)/g, (_, alt, fname) => {
      const url = `/api/generations/${encodeURIComponent(genId)}/files/${encodeURIComponent(fname)}`;
      return `<img src="${url}" alt="${alt}" />`;
    });
    s = s.replace(/\[([^\]]+)\]\(\.\/([^)]+)\)/g, (_, label, fname) => {
      const url = `/api/generations/${encodeURIComponent(genId)}/files/${encodeURIComponent(fname)}`;
      return `<a href="${url}" target="_blank" rel="noopener">${label}</a>`;
    });
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return s;
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    if (!line.trim()) {
      closeBlocks();
      continue;
    }
    if (line.startsWith("---")) {
      closeBlocks();
      html += "<hr />";
      continue;
    }
    if (line.startsWith("# ")) {
      closeBlocks();
      html += `<h1>${inlineFormat(line.slice(2))}</h1>`;
      continue;
    }
    if (line.startsWith("## ")) {
      closeBlocks();
      html += `<h2>${inlineFormat(line.slice(3))}</h2>`;
      continue;
    }
    if (line.startsWith("### ")) {
      closeBlocks();
      html += `<h3>${inlineFormat(line.slice(4))}</h3>`;
      continue;
    }
    if (line.startsWith("> ")) {
      closeBlocks();
      html += `<blockquote>${inlineFormat(line.slice(2))}</blockquote>`;
      continue;
    }
    if (line.startsWith("|") && line.endsWith("|")) {
      const cells = line
        .slice(1, -1)
        .split("|")
        .map((c) => c.trim());
      if (cells.every((c) => /^:?-{2,}:?$/.test(c))) {
        tableHeaderDone = true;
        continue;
      }
      if (!inTable) {
        closeBlocks();
        inTable = true;
        tableHeaderDone = false;
        html += "<table><thead><tr>" + cells.map((c) => `<th>${inlineFormat(c)}</th>`).join("") + "</tr></thead><tbody>";
      } else if (!tableHeaderDone) {
        html += "<tr>" + cells.map((c) => `<th>${inlineFormat(c)}</th>`).join("") + "</tr>";
      } else {
        html += "<tr>" + cells.map((c) => `<td>${inlineFormat(c)}</td>`).join("") + "</tr>";
      }
      continue;
    }
    if (line.startsWith("- ") || line.startsWith("* ")) {
      if (inTable) closeBlocks();
      if (!inList) {
        html += "<ul>";
        inList = true;
      }
      html += `<li>${inlineFormat(line.slice(2))}</li>`;
      continue;
    }
    closeBlocks();
    html += `<p>${inlineFormat(line)}</p>`;
  }
  closeBlocks();
  return html;
}

function applyIframeTheme() {
  const frame = $("htmlPreviewFrame");
  try {
    const doc = frame.contentDocument;
    if (!doc || !doc.documentElement) return;
    if (state.previewDark) {
      doc.documentElement.setAttribute("data-theme", "dark");
    } else {
      doc.documentElement.removeAttribute("data-theme");
    }
  } catch {
    // ignore
  }
}

async function openGenerationById(genId) {
  const r = await fetch(`/api/generations/${encodeURIComponent(genId)}`);
  if (r.ok) {
    const loaded = await r.json();
    await displayRecord(loaded);
  }
}

function buildDiffItems(diff) {
  if (!diff) return [];
  const items = [];
  for (const x of diff.nodes_added || []) items.push({ kind: "add", text: `+ Node: ${x}` });
  for (const x of diff.nodes_removed || []) items.push({ kind: "del", text: `- Node: ${x}` });
  for (const x of diff.nodes_modified || []) items.push({ kind: "mod", text: `~ Node: ${x}` });
  for (const x of diff.groups_added || []) items.push({ kind: "add", text: `+ Group: ${x}` });
  for (const x of diff.groups_removed || []) items.push({ kind: "del", text: `- Group: ${x}` });
  for (const x of diff.groups_modified || []) items.push({ kind: "mod", text: `~ Group: ${x}` });
  for (const x of diff.edges_added || []) items.push({ kind: "add", text: `+ Edge: ${x}` });
  for (const x of diff.edges_removed || []) items.push({ kind: "del", text: `- Edge: ${x}` });
  for (const x of diff.edges_modified || []) items.push({ kind: "mod", text: `~ Edge: ${x}` });
  for (const x of diff.metadata_changes || []) items.push({ kind: "mod", text: `~ ${x}` });
  return items;
}

function renderDiffBadges(container, diff) {
  container.innerHTML = "";
  const items = buildDiffItems(diff);
  if (items.length === 0) return;
  for (const it of items) {
    const span = document.createElement("span");
    span.className = `diff-pill diff-pill-${it.kind}`;
    span.textContent = it.text;
    container.appendChild(span);
  }
}

function renderDiffSummaryCard(rec) {
  const card = $("diffSummaryCard");
  const diff = rec.diff_from_parent;
  if (!diff) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");
  $("diffVersionPair").textContent = `v${diff.from_version} → v${diff.to_version}`;
  $("diffHeadline").textContent = diff.headline || "Updated diagram";
  renderDiffBadges($("diffBadgesList"), diff);
}

function buildExplainNode(side) {
  const wrap = document.createDocumentFragment();
  const addSection = (label, node) => {
    const h = document.createElement("div");
    h.className = "explain-label";
    h.textContent = label;
    wrap.append(h, node);
  };
  const para = (text) => {
    const p = document.createElement("p");
    p.className = "explain-text";
    p.textContent = text;
    return p;
  };
  const list = (items, cls = "") => {
    const ul = document.createElement("ul");
    ul.className = `explain-list ${cls}`;
    for (const t of items) {
      const li = document.createElement("li");
      li.textContent = t;
      ul.appendChild(li);
    }
    return ul;
  };
  const stats = side.stats || {};
  const statLine = document.createElement("div");
  statLine.className = "explain-stats";
  statLine.textContent = `${stats.nodes ?? 0} nodes · ${stats.groups ?? 0} groups · ${stats.edges ?? 0} edges`;
  wrap.appendChild(statLine);
  if (side.architecture_summary) addSection("Architecture explanation", para(side.architecture_summary));
  if (side.key_flows && side.key_flows.length) addSection("Key flows", list(side.key_flows));
  if (side.reasoning) addSection("AI reasoning", para(side.reasoning));
  if (side.change_notes && side.change_notes.length) addSection("Decisions / changes", list(side.change_notes));
  if (!side.architecture_summary && !side.reasoning) {
    const n = document.createElement("div");
    n.className = "empty-note";
    n.textContent = "No explanation stored for this version (generated before reasoning was added).";
    wrap.appendChild(n);
  }
  return wrap;
}

function renderReasoningCard(rec) {
  const card = $("reasoningCard");
  const spec = rec.spec || {};
  const notes = spec.change_notes || [];
  if (!spec.reasoning && notes.length === 0) {
    card.classList.add("hidden");
    card.innerHTML = "";
    return;
  }
  card.innerHTML = "";
  const head = document.createElement("div");
  head.className = "reasoning-head";
  const pill = document.createElement("span");
  pill.className = "pill pill-ink";
  pill.textContent = `v${rec.version || 1}`;
  const t = document.createElement("span");
  t.className = "diff-headline";
  t.textContent = rec.parent_id ? "Why the AI changed this version" : "Why the AI designed it this way";
  head.append(pill, t);
  card.appendChild(head);
  if (spec.reasoning) {
    const p = document.createElement("p");
    p.className = "explain-text";
    p.textContent = spec.reasoning;
    card.appendChild(p);
  }
  if (notes.length) {
    const ul = document.createElement("ul");
    ul.className = "explain-list";
    for (const n of notes) {
      const li = document.createElement("li");
      li.textContent = n;
      ul.appendChild(li);
    }
    card.appendChild(ul);
  }
  card.classList.remove("hidden");
}

function activateOutputTab(tabName) {
  document.querySelectorAll(".tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-pane").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tabName}`);
  });
}

async function loadComparison(baseId, targetId) {
  const detailEl = $("compareDiffDetail");
  if (!baseId || !targetId) return;
  try {
    const res = await fetch(
      `/api/generations/compare?base=${encodeURIComponent(baseId)}&target=${encodeURIComponent(targetId)}`
    );
    if (!res.ok) {
      detailEl.textContent = `Compare failed (HTTP ${res.status}). Restart the server and hard-refresh (Cmd+Shift+R).`;
      detailEl.classList.remove("hidden");
      return;
    }
    const data = await res.json();
    const isDark = state.compareTheme === "dark";
    const ts = Date.now();

    $("compareBaseBadge").textContent = `v${data.base.version}`;
    $("compareBaseTitle").textContent = data.base.title;
    $("compareBasePrompt").textContent = data.base.prompt || "";
    const baseImgUrl = (isDark ? data.base.png_dark_url : data.base.png_light_url) + `?t=${ts}`;
    $("compareBaseImg").src = baseImgUrl;
    $("compareBaseLink").href = isDark ? data.base.png_dark_url : data.base.png_light_url;

    $("compareTargetBadge").textContent = `v${data.target.version}`;
    $("compareTargetTitle").textContent = data.target.title;
    $("compareTargetPrompt").textContent = data.target.prompt || "";
    const targetImgUrl = (isDark ? data.target.png_dark_url : data.target.png_light_url) + `?t=${ts}`;
    $("compareTargetImg").src = targetImgUrl;
    $("compareTargetLink").href = isDark ? data.target.png_dark_url : data.target.png_light_url;

    $("compareBaseExplain").replaceChildren(buildExplainNode(data.base));
    $("compareTargetExplain").replaceChildren(buildExplainNode(data.target));

    detailEl.innerHTML = "";
    const head = document.createElement("div");
    head.className = "diff-summary-head";
    const titleWrap = document.createElement("div");
    titleWrap.className = "diff-summary-title";
    const pairPill = document.createElement("span");
    pairPill.className = "pill pill-ink";
    pairPill.textContent = `v${data.diff.from_version} → v${data.diff.to_version}`;
    const hText = document.createElement("span");
    hText.className = "diff-headline";
    hText.textContent = data.diff.headline;
    titleWrap.append(pairPill, hText);
    head.appendChild(titleWrap);

    const badges = document.createElement("div");
    badges.className = "diff-badges-list";
    renderDiffBadges(badges, data.diff);
    detailEl.append(head);
    if (badges.childElementCount > 0) detailEl.append(badges);
    if (data.target.reasoning || (data.target.change_notes || []).length) {
      const why = document.createElement("div");
      why.className = "compare-why";
      const lbl = document.createElement("div");
      lbl.className = "explain-label";
      lbl.textContent = `Why v${data.target.version} differs from v${data.base.version} (AI reasoning)`;
      why.appendChild(lbl);
      if (data.target.reasoning) {
        const p = document.createElement("p");
        p.className = "explain-text";
        p.textContent = data.target.reasoning;
        why.appendChild(p);
      }
      detailEl.append(why);
    }
    detailEl.classList.remove("hidden");

    if (
      state.currentRecord &&
      targetId === state.currentRecord.id &&
      $("diffSummaryCard").classList.contains("hidden") &&
      data.diff
    ) {
      renderDiffSummaryCard({ ...state.currentRecord, diff_from_parent: data.diff });
    }
  } catch (err) {
    detailEl.textContent = `Compare failed: ${err && err.message ? err.message : err}`;
    detailEl.classList.remove("hidden");
  }
}

async function populateCompareSelectors(rec, items) {
  const emptyNote = $("compareEmptyNote");
  const content = $("compareContent");
  const baseSel = $("compareBaseSelect");
  const targetSel = $("compareTargetSelect");

  let others = [];
  try {
    const r = await fetch("/api/generations");
    if (r.ok) {
      const all = (await r.json()).items || [];
      const ids = new Set((items || []).map((i) => i.id));
      others = all.filter((g) => !ids.has(g.id));
    }
  } catch {
    others = [];
  }
  const lineage = items || [];
  if (lineage.length + others.length < 2) {
    emptyNote.classList.remove("hidden");
    content.classList.add("hidden");
    return;
  }
  emptyNote.classList.add("hidden");
  content.classList.remove("hidden");

  const fill = (sel) => {
    sel.innerHTML = "";
    const addGroup = (label, list) => {
      if (!list.length) return;
      const og = document.createElement("optgroup");
      og.label = label;
      for (const item of list) {
        const opt = document.createElement("option");
        opt.value = item.id;
        opt.textContent = `v${item.version || 1} — ${item.title}`;
        og.appendChild(opt);
      }
      sel.appendChild(og);
    };
    addGroup("This version history", lineage);
    addGroup("Other diagrams", others);
  };
  fill(baseSel);
  fill(targetSel);

  const pool = [...lineage, ...others];
  const defaultBase =
    (rec.parent_id && pool.some((i) => i.id === rec.parent_id) && rec.parent_id) ||
    (pool.find((i) => i.id !== rec.id) || pool[0]).id;
  baseSel.value = defaultBase;
  targetSel.value = rec.id;

  loadComparison(baseSel.value, targetSel.value);
}

async function loadLineage(rec) {
  const bar = $("lineageBar");
  const chips = $("lineageChips");
  const prevBtn = $("lineagePrevBtn");
  const nextBtn = $("lineageNextBtn");
  chips.innerHTML = "";
  state.lineageItems = [];

  try {
    const res = await fetch(`/api/generations/${encodeURIComponent(rec.id)}/lineage`);
    if (!res.ok) {
      bar.classList.add("hidden");
      populateCompareSelectors(rec, []);
      return;
    }
    const data = await res.json();
    const items = data.items || [];
    state.lineageItems = items;
    populateCompareSelectors(rec, items);
    if (items.length <= 1) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");

    const curIdx = items.findIndex((item) => item.id === rec.id);
    prevBtn.disabled = curIdx <= 0;
    nextBtn.disabled = curIdx === -1 || curIdx >= items.length - 1;
    prevBtn.onclick = () => {
      if (curIdx > 0) openGenerationById(items[curIdx - 1].id);
    };
    nextBtn.onclick = () => {
      if (curIdx >= 0 && curIdx < items.length - 1) openGenerationById(items[curIdx + 1].id);
    };

    items.forEach((item, idx) => {
      if (idx > 0) {
        const sep = document.createElement("span");
        sep.className = "lineage-arrow";
        sep.textContent = "→";
        chips.appendChild(sep);
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lineage-chip" + (item.id === rec.id ? " active" : "");
      btn.textContent = `v${item.version}`;
      btn.title = `${item.title} — ${item.prompt}`;
      btn.onclick = () => {
        if (item.id !== rec.id) openGenerationById(item.id);
      };
      chips.appendChild(btn);
    });
  } catch {
    bar.classList.add("hidden");
  }
}

function renderReferencePreviews() {
  const grid = $("refImagesPreview");
  const clearBtn = $("clearRefBtn");
  grid.innerHTML = "";
  if (state.referenceImages.length === 0) {
    grid.classList.add("hidden");
    clearBtn.classList.add("hidden");
    return;
  }
  grid.classList.remove("hidden");
  clearBtn.classList.remove("hidden");

  state.referenceImages.forEach((img, idx) => {
    const card = document.createElement("div");
    card.className = "ref-thumb-card";
    card.onclick = (ev) => ev.stopPropagation();

    const thumb = document.createElement("img");
    thumb.src = img.previewUrl;
    thumb.alt = img.name;

    const meta = document.createElement("div");
    meta.className = "ref-thumb-meta";
    const name = document.createElement("div");
    name.className = "ref-thumb-name";
    name.textContent = img.name;
    const size = document.createElement("div");
    size.className = "ref-thumb-size";
    size.textContent = `${Math.max(1, Math.round(img.sizeBytes / 1024))} KB`;
    meta.append(name, size);

    const rm = document.createElement("button");
    rm.type = "button";
    rm.className = "ref-thumb-remove";
    rm.textContent = "×";
    rm.title = "Remove reference image";
    rm.onclick = (ev) => {
      ev.stopPropagation();
      state.referenceImages.splice(idx, 1);
      renderReferencePreviews();
    };

    card.append(thumb, meta, rm);
    grid.appendChild(card);
  });
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error(`Failed to read ${file.name}`));
    reader.readAsDataURL(file);
  });
}

function maybeDownscaleDataUrl(dataUrl, mediaType) {
  return new Promise((resolve) => {
    if (mediaType === "image/gif") {
      resolve({ dataUrl, mediaType });
      return;
    }
    const img = new Image();
    img.onload = () => {
      const maxDim = 1600;
      const w = img.naturalWidth || 0;
      const h = img.naturalHeight || 0;
      if (w <= maxDim && h <= maxDim && dataUrl.length < 3_500_000) {
        resolve({ dataUrl, mediaType });
        return;
      }
      const scale = Math.min(1, maxDim / Math.max(w, h, 1));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(w * scale));
      canvas.height = Math.max(1, Math.round(h * scale));
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      const outType = mediaType === "image/png" ? "image/png" : "image/jpeg";
      const outUrl = canvas.toDataURL(outType, 0.9);
      resolve({ dataUrl: outUrl, mediaType: outType });
    };
    img.onerror = () => resolve({ dataUrl, mediaType });
    img.src = dataUrl;
  });
}

function extractClipboardImages(clipboardData) {
  if (!clipboardData) return [];
  const collected = [];
  const seen = new Set();

  const pushFile = (file) => {
    if (!file || !file.type || !file.type.startsWith("image/")) return;
    const key = `${file.name || ""}:${file.type}:${file.size || 0}`;
    if (seen.has(key)) return;
    seen.add(key);
    collected.push(file);
  };

  if (clipboardData.items) {
    for (const item of Array.from(clipboardData.items)) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        pushFile(item.getAsFile());
      }
    }
  }
  if (clipboardData.files) {
    for (const file of Array.from(clipboardData.files)) {
      pushFile(file);
    }
  }
  return collected;
}

async function addReferenceFiles(fileList) {
  const statusEl = $("generateStatus");
  const files = Array.from(fileList || []);
  let addedCount = 0;
  for (const file of files) {
    if (state.referenceImages.length >= MAX_REF_IMAGES) {
      showStatus(statusEl, `Maximum ${MAX_REF_IMAGES} reference images per request.`, "err");
      break;
    }
    const mime = file.type || "image/png";
    if (!ALLOWED_IMAGE_TYPES.has(mime)) {
      showStatus(statusEl, `Unsupported image format "${file.name}". Use PNG, JPEG, WebP, or GIF.`, "err");
      continue;
    }
    try {
      const rawUrl = await readFileAsDataUrl(file);
      const { dataUrl, mediaType } = await maybeDownscaleDataUrl(rawUrl, mime);
      const sepIdx = dataUrl.indexOf(";base64,");
      const b64 = sepIdx !== -1 ? dataUrl.slice(sepIdx + 8) : dataUrl;
      const ext = mediaType.split("/")[1] || "png";
      const rawName = (file.name || "").trim();
      const displayName =
        !rawName || rawName === "image.png"
          ? `pasted-image-${state.referenceImages.length + 1}.${ext}`
          : rawName;
      state.referenceImages.push({
        name: displayName,
        media_type: mediaType,
        data_base64: b64,
        previewUrl: dataUrl,
        sizeBytes: Math.round((b64.length * 3) / 4),
      });
      addedCount += 1;
    } catch (err) {
      showStatus(statusEl, err.message, "err");
    }
  }
  renderReferencePreviews();
  return addedCount;
}

function renderMemoryTrail(rec) {
  const box = $("memoryTrailBox");
  const summary = $("memoryTrailSummary");
  const list = $("memoryTrailList");
  const history = rec.conversation_history || [];
  list.innerHTML = "";
  if (history.length === 0) {
    box.classList.add("hidden");
    return;
  }
  box.classList.remove("hidden");
  summary.textContent = `Prompt memory trail (${history.length} ${history.length === 1 ? "version" : "versions"})`;
  for (const entry of history) {
    const li = document.createElement("li");
    const badge = document.createElement("code");
    badge.textContent = `v${entry.version}`;
    const txt = document.createElement("span");
    txt.textContent = entry.prompt;
    li.append(badge, txt);
    if (entry.reference_names && entry.reference_names.length > 0) {
      for (const rname of entry.reference_names) {
        const refTag = document.createElement("span");
        refTag.className = "memory-ref-pill";
        refTag.textContent = `ref: ${rname}`;
        li.appendChild(refTag);
      }
    }
    list.appendChild(li);
  }
}

async function displayRecord(rec) {
  state.currentRecord = rec;
  $("resultsSection").classList.remove("hidden");
  $("resultTitle").textContent = rec.title;
  $("resultMeta").textContent = `v${rec.version || 1} · ${rec.provider_format} · ${rec.model} · ${rec.id}`;
  setRefineMode(rec);
  renderDiffSummaryCard(rec);
  renderReasoningCard(rec);
  renderMemoryTrail(rec);
  loadLineage(rec);

  const wb = $("warningsBanner");
  if (rec.warnings && rec.warnings.length > 0) {
    wb.textContent = "Notes: " + rec.warnings.join(" | ");
    wb.classList.remove("hidden");
  } else {
    wb.classList.add("hidden");
  }

  const dlBar = $("downloadBar");
  dlBar.innerHTML = "";
  const labelMap = {
    "diagram.png": "PNG (Light)",
    "diagram-dark.png": "PNG (Dark)",
    "diagram.svg": "SVG (Light)",
    "diagram-dark.svg": "SVG (Dark)",
    "diagram.html": "HTML",
    "diagram.md": "MD",
  };
  for (const f of rec.files) {
    if (!labelMap[f.name]) continue;
    const a = document.createElement("a");
    a.className = "btn btn-secondary btn-compact";
    a.href = f.download_url;
    a.download = f.name;
    a.textContent = labelMap[f.name];
    dlBar.appendChild(a);
  }
  const zipBtn = document.createElement("a");
  zipBtn.className = "btn btn-primary btn-compact";
  zipBtn.href = rec.bundle_zip_url;
  zipBtn.textContent = "All (.zip)";
  dlBar.appendChild(zipBtn);

  const htmlFile = rec.files.find((f) => f.name === "diagram.html");
  if (htmlFile) {
    $("openFullscreenLink").href = htmlFile.url;
    $("htmlPreviewFrame").src = htmlFile.url;
  }

  const ts = Date.now();
  $("pngLightImg").src = `/api/generations/${encodeURIComponent(rec.id)}/files/diagram.png?t=${ts}`;
  $("pngDarkImg").src = `/api/generations/${encodeURIComponent(rec.id)}/files/diagram-dark.png?t=${ts}`;

  try {
    const [rL, rD] = await Promise.all([
      fetch(`/api/generations/${encodeURIComponent(rec.id)}/files/diagram.svg`),
      fetch(`/api/generations/${encodeURIComponent(rec.id)}/files/diagram-dark.svg`),
    ]);
    state.svgLightText = await rL.text();
    state.svgDarkText = await rD.text();
    $("svgLightContainer").innerHTML = state.svgLightText;
    $("svgDarkContainer").innerHTML = state.svgDarkText;
  } catch {
    $("svgLightContainer").textContent = "Failed to load SVG.";
  }

  $("mdRawView").textContent = rec.markdown || "";
  $("mdRenderedView").innerHTML = renderSimpleMarkdown(rec.markdown || "", rec.id);

  $("specJsonEditor").value = JSON.stringify(rec.spec, null, 2);

  document.querySelectorAll(".history-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.id === rec.id);
  });
}

async function refreshHistory() {
  const res = await fetch("/api/generations");
  const data = await res.json();
  const list = $("historyList");
  list.innerHTML = "";
  if (!data.items || data.items.length === 0) {
    list.innerHTML = '<div class="empty-note">No generated diagrams yet.</div>';
    return;
  }
  for (const item of data.items) {
    const row = document.createElement("div");
    row.className = "history-item";
    row.dataset.id = item.id;
    if (state.currentRecord && state.currentRecord.id === item.id) {
      row.classList.add("active");
    }

    const left = document.createElement("div");
    const titleRow = document.createElement("div");
    titleRow.className = "history-title-row";
    const title = document.createElement("div");
    title.className = "history-title";
    title.textContent = item.title;
    const vTag = document.createElement("span");
    vTag.className = "version-tag";
    vTag.textContent = `v${item.version || 1}`;
    titleRow.append(vTag, title);
    const meta = document.createElement("div");
    meta.className = "history-meta";
    meta.textContent = `${item.provider_format || "manual"} · ${item.model || ""}`;
    left.append(titleRow, meta);

    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn btn-ghost btn-compact";
    del.textContent = "Delete";
    del.onclick = async (ev) => {
      ev.stopPropagation();
      await fetch(`/api/generations/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      if (state.refineParent && state.refineParent.id === item.id) {
        setRefineMode(null);
      }
      if (state.currentRecord && state.currentRecord.id === item.id) {
        state.currentRecord = null;
        $("resultsSection").classList.add("hidden");
      } else if (state.currentRecord) {
        loadLineage(state.currentRecord);
      }
      await refreshHistory();
    };

    row.onclick = async () => {
      await openGenerationById(item.id);
    };

    row.append(left, del);
    list.appendChild(row);
  }
}

async function init() {
  $("navNewDiagramBtn").onclick = () => {
    setRefineMode(null);
    $("promptInput").value = "";
    state.referenceImages = [];
    renderReferencePreviews();
    $("promptInput").focus();
  };

  document.querySelectorAll(".seg-btn[data-format]").forEach((btn) => {
    btn.onclick = () => {
      setProviderFormat(btn.dataset.format);
      persistLastConfig();
    };
  });

  $("presetSelect").onchange = (ev) => {
    const preset = PRESETS[ev.target.value];
    if (preset) {
      applyLLMConfigToForm(preset);
      persistLastConfig();
    }
  };

  $("toggleKeyBtn").onclick = () => {
    const inp = $("apiKeyInput");
    const isPass = inp.type === "password";
    inp.type = isPass ? "text" : "password";
    $("toggleKeyBtn").textContent = isPass ? "Hide" : "Show";
  };

  let envDefaults = null;
  try {
    const [hRes, dRes] = await Promise.all([
      fetch("/api/health"),
      fetch("/api/config/defaults"),
    ]);
    const health = await hRes.json();
    const hb = $("healthBadge");
    if (health.status === "ok" && health.playwright_installed) {
      hb.textContent = "Runtime OK";
      hb.className = "pill pill-ok";
    } else {
      hb.textContent = "Playwright missing";
      hb.className = "pill pill-err";
    }

    envDefaults = await dRes.json();
    applyLLMConfigToForm(envDefaults);
    $("serverKeyStatus").textContent = envDefaults.has_server_api_key ? "(configured)" : "(empty)";
    if (envDefaults.has_server_api_key) {
      $("useServerKeyChk").checked = true;
    }
  } catch {
    $("healthBadge").textContent = "Server offline";
    $("healthBadge").className = "pill pill-err";
  }

  try {
    const curFp = envDefaults ? envFingerprint(envDefaults) : null;
    const prevFp = localStorage.getItem(STORAGE_ENV_FP_KEY);
    if (curFp && curFp !== prevFp) {
      // .env changed (or first load with env fingerprint): prefer fresh .env defaults
      localStorage.setItem(STORAGE_ENV_FP_KEY, curFp);
      localStorage.removeItem(STORAGE_LAST_CFG_KEY);
    } else {
      const saved = JSON.parse(localStorage.getItem(STORAGE_LAST_CFG_KEY) || "null");
      if (saved) {
        if (!saved.base_url && envDefaults && envDefaults.base_url) {
          saved.base_url = envDefaults.base_url;
        }
        if (!saved.model && envDefaults && envDefaults.model) {
          saved.model = envDefaults.model;
        }
        applyLLMConfigToForm(saved);
      }
    }
  } catch {
    // ignore
  }

  $("resetEnvBtn").onclick = async () => {
    const box = $("testResultBox");
    try {
      const res = await fetch("/api/config/defaults");
      const defaults = await res.json();
      localStorage.removeItem(STORAGE_LAST_CFG_KEY);
      localStorage.setItem(STORAGE_ENV_FP_KEY, envFingerprint(defaults));
      applyLLMConfigToForm({ ...defaults, api_key: "" });
      $("useServerKeyChk").checked = !!defaults.has_server_api_key;
      $("serverKeyStatus").textContent = defaults.has_server_api_key ? "(configured)" : "(empty)";
      showStatus(box, `Loaded .env defaults (${defaults.provider_format} · ${defaults.model}).`, "ok");
    } catch (e) {
      showStatus(box, `Failed to load .env defaults: ${e.message}`, "err");
    }
  };

  renderProfiles();
  await refreshHistory();

  $("saveProfileBtn").onclick = () => {
    let cfg;
    try {
      cfg = getLLMConfigFromForm();
    } catch (e) {
      showStatus($("testResultBox"), e.message, "err");
      return;
    }
    const name = prompt("Profile name (saved locally in browser):", cfg.model || "My Provider");
    if (!name || !name.trim()) return;
    const profiles = loadProfiles();
    profiles.push({ name: name.trim(), config: cfg });
    localStorage.setItem(STORAGE_PROFILES_KEY, JSON.stringify(profiles));
    renderProfiles();
    showStatus($("testResultBox"), `Saved profile "${name.trim()}".`, "ok");
  };

  $("testLlmBtn").onclick = async () => {
    const box = $("testResultBox");
    let cfg;
    try {
      cfg = getLLMConfigFromForm();
    } catch (e) {
      showStatus(box, e.message, "err");
      return;
    }
    persistLastConfig();
    showStatus(box, `Testing ${cfg.provider_format} endpoint...`, "info");
    setButtonLoading($("testLlmBtn"), true, "Testing…");
    try {
      const res = await fetch("/api/llm/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ llm: cfg }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(formatApiError(body, "Connection failed"));
      showStatus(
        box,
        `Connected (${body.latency_ms} ms) to ${body.endpoint} — reply: "${body.reply}"`,
        "ok"
      );
    } catch (e) {
      showStatus(box, e.message, "err");
    } finally {
      setButtonLoading($("testLlmBtn"), false);
    }
  };

  document.querySelectorAll(".chip[data-example]").forEach((btn) => {
    btn.onclick = () => {
      $("promptInput").value = EXAMPLES[btn.dataset.example] || "";
    };
  });
  document.querySelectorAll(".chip[data-refine-example]").forEach((btn) => {
    btn.onclick = () => {
      $("promptInput").value = btn.dataset.refineExample || "";
    };
  });

  // Unified chat-style prompt composer: paste anywhere, drag & drop, or browse
  const dropzone = $("refDropzone");
  const fileInput = $("refImageInput");
  const promptInput = $("promptInput");

  $("browseRefBtn").onclick = (ev) => {
    ev.stopPropagation();
    fileInput.click();
  };
  $("clearRefBtn").onclick = (ev) => {
    ev.stopPropagation();
    state.referenceImages = [];
    fileInput.value = "";
    renderReferencePreviews();
  };
  dropzone.addEventListener("click", (ev) => {
    if (!ev.target.closest("button") && !ev.target.closest(".ref-thumb-card")) {
      promptInput.focus();
    }
  });
  fileInput.onchange = async (ev) => {
    await addReferenceFiles(ev.target.files);
    fileInput.value = "";
  };

  dropzone.addEventListener("dragover", (ev) => {
    ev.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", (ev) => {
    if (!dropzone.contains(ev.relatedTarget)) {
      dropzone.classList.remove("dragover");
    }
  });
  dropzone.addEventListener("drop", async (ev) => {
    ev.preventDefault();
    dropzone.classList.remove("dragover");
    if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length > 0) {
      await addReferenceFiles(ev.dataTransfer.files);
      promptInput.focus();
    }
  });

  // Document-level paste listener so pasting an image works inside prompt OR anywhere on page
  document.addEventListener("paste", async (ev) => {
    const imgFiles = extractClipboardImages(ev.clipboardData);
    if (imgFiles.length === 0) return;

    const plainText = ev.clipboardData ? ev.clipboardData.getData("text/plain") : "";
    if (!plainText) {
      ev.preventDefault();
    }
    const added = await addReferenceFiles(imgFiles);
    if (added > 0) {
      dropzone.classList.remove("paste-flash");
      void dropzone.offsetWidth;
      dropzone.classList.add("paste-flash");
      promptInput.focus();
    }
  });

  $("newDiagramBtn").onclick = () => {
    setRefineMode(null);
    $("promptInput").value = "";
    state.referenceImages = [];
    renderReferencePreviews();
    $("promptInput").focus();
  };
  $("refineThisBtn").onclick = () => {
    if (state.currentRecord) {
      setRefineMode(state.currentRecord);
      $("promptInput").focus();
    }
  };

  $("generateBtn").onclick = async () => {
    const statusEl = $("generateStatus");
    const promptVal = $("promptInput").value.trim();
    if (promptVal.length < 3 && state.referenceImages.length === 0) {
      showStatus(statusEl, "Please enter a prompt or attach at least one reference image.", "err");
      return;
    }
    let cfg;
    try {
      cfg = getLLMConfigFromForm();
    } catch (e) {
      showStatus(statusEl, e.message, "err");
      return;
    }

    let baseSpec = null;
    if (state.refineParent && $("useEditedSpecChk").checked) {
      try {
        baseSpec = JSON.parse($("specJsonEditor").value);
      } catch (e) {
        showStatus(statusEl, `Edited Spec JSON is invalid: ${e.message}`, "err");
        return;
      }
    }
    persistLastConfig();
    hideStatus(statusEl);

    const abortCtrl = new AbortController();
    const isRefine = !!state.refineParent;
    const actionLabel = isRefine
      ? `Refining v${state.refineParent.version || 1} with ${cfg.provider_format} (${cfg.model})…`
      : `Generating with ${cfg.provider_format} (${cfg.model})…`;

    setButtonLoading($("generateBtn"), true, isRefine ? "Refining…" : "Generating…");
    startLoadingTracker({
      title: actionLabel,
      mode: "generate",
      abortController: abortCtrl,
    });
    try {
      const payload = {
        prompt: promptVal,
        llm: cfg,
        title_override: $("titleInput").value.trim() || null,
        lang: $("langSelect").value,
        show_canvas_legend: $("legendChk").checked,
        reference_images: state.referenceImages.map(({ name, media_type, data_base64 }) => ({
          name,
          media_type,
          data_base64,
        })),
      };
      if (state.refineParent) {
        payload.parent_generation_id = state.refineParent.id;
        if (baseSpec) {
          payload.base_spec = baseSpec;
        }
      }
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: abortCtrl.signal,
      });
      const body = await res.json();
      if (!res.ok) throw new Error(formatApiError(body, "Generation failed"));
      hideStatus(statusEl);
      $("promptInput").value = "";
      state.referenceImages = [];
      renderReferencePreviews();
      await displayRecord(body);
      await refreshHistory();
    } catch (e) {
      if (e.name === "AbortError") {
        showStatus(statusEl, "Generation cancelled.", "info");
      } else {
        showStatus(statusEl, e.message, "err");
      }
    } finally {
      stopLoadingTracker();
      setButtonLoading($("generateBtn"), false);
      setRefineMode(state.refineParent);
    }
  };

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.onclick = () => activateOutputTab(tab.dataset.tab);
  });

  $("jumpCompareBtn").onclick = () => {
    activateOutputTab("compare");
  };

  $("compareBaseSelect").onchange = () => {
    loadComparison($("compareBaseSelect").value, $("compareTargetSelect").value);
  };
  $("compareTargetSelect").onchange = () => {
    loadComparison($("compareBaseSelect").value, $("compareTargetSelect").value);
  };
  document.querySelectorAll(".compare-theme-btn").forEach((btn) => {
    btn.onclick = () => {
      state.compareTheme = btn.dataset.theme === "dark" ? "dark" : "light";
      document.querySelectorAll(".compare-theme-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.theme === state.compareTheme);
      });
      loadComparison($("compareBaseSelect").value, $("compareTargetSelect").value);
    };
  });

  $("htmlPreviewFrame").addEventListener("load", applyIframeTheme);
  $("previewThemeToggleBtn").onclick = () => {
    state.previewDark = !state.previewDark;
    $("previewThemeToggleBtn").textContent = state.previewDark ? "Preview: Dark" : "Preview: Light";
    applyIframeTheme();
  };

  $("copySvgLightBtn").onclick = async () => {
    await navigator.clipboard.writeText(state.svgLightText);
  };
  $("copySvgDarkBtn").onclick = async () => {
    await navigator.clipboard.writeText(state.svgDarkText);
  };

  $("toggleMdModeBtn").onclick = () => {
    state.mdRawMode = !state.mdRawMode;
    $("mdRawView").classList.toggle("hidden", !state.mdRawMode);
    $("mdRenderedView").classList.toggle("hidden", state.mdRawMode);
    $("toggleMdModeBtn").textContent = state.mdRawMode ? "View rendered" : "View raw .md";
  };
  $("copyMdBtn").onclick = async () => {
    if (state.currentRecord) {
      await navigator.clipboard.writeText(state.currentRecord.markdown || "");
    }
  };

  $("copySpecBtn").onclick = async () => {
    await navigator.clipboard.writeText($("specJsonEditor").value);
  };
  $("rerenderBtn").onclick = async () => {
    const statusEl = $("generateStatus");
    let spec;
    try {
      spec = JSON.parse($("specJsonEditor").value);
    } catch (e) {
      showStatus(statusEl, `Invalid Spec JSON: ${e.message}`, "err");
      return;
    }
    hideStatus(statusEl);
    setButtonLoading($("rerenderBtn"), true, "Re-rendering…");
    startLoadingTracker({
      title: "Re-rendering HTML, PNG, SVG & Markdown from edited Spec JSON…",
      mode: "rerender",
    });
    try {
      const res = await fetch("/api/rerender", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          spec,
          source_generation_id: state.currentRecord ? state.currentRecord.id : null,
        }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(formatApiError(body, "Re-render failed"));
      hideStatus(statusEl);
      await displayRecord(body);
      await refreshHistory();
    } catch (e) {
      showStatus(statusEl, e.message, "err");
    } finally {
      stopLoadingTracker();
      setButtonLoading($("rerenderBtn"), false);
    }
  };

  $("refreshHistoryBtn").onclick = refreshHistory;

  // Collapsible fixed sidebar
  const STORAGE_SIDEBAR_KEY = "wsd_sidebar_collapsed_v1";
  const applySidebar = (collapsed) => {
    $("workspaceGrid").classList.toggle("sidebar-collapsed", collapsed);
    const btn = $("sidebarToggleBtn");
    btn.setAttribute("aria-expanded", String(!collapsed));
    btn.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Minimize sidebar");
    btn.title = collapsed ? "Expand sidebar" : "Minimize sidebar";
    try {
      localStorage.setItem(STORAGE_SIDEBAR_KEY, collapsed ? "1" : "0");
    } catch {}
  };
  applySidebar(localStorage.getItem(STORAGE_SIDEBAR_KEY) === "1");
  $("sidebarToggleBtn").onclick = () =>
    applySidebar(!$("workspaceGrid").classList.contains("sidebar-collapsed"));
  document.querySelectorAll("[data-rail-target]").forEach((b) => {
    b.onclick = () => {
      applySidebar(false);
      const target = $(b.dataset.railTarget);
      setTimeout(() => target && target.scrollIntoView({ block: "start", behavior: "smooth" }), 50);
    };
  });

  // Regenerate current diagram as a new tracked version
  $("regenerateBtn").onclick = async () => {
    const rec = state.currentRecord;
    if (!rec) return;
    const statusEl = $("generateStatus");
    let cfg;
    try {
      cfg = getLLMConfigFromForm();
    } catch (e) {
      showStatus(statusEl, e.message, "err");
      return;
    }
    persistLastConfig();
    hideStatus(statusEl);
    const abortCtrl = new AbortController();
    setButtonLoading($("regenerateBtn"), true, "Regenerating…");
    startLoadingTracker({
      title: `Regenerating v${rec.version || 1} as v${(rec.version || 1) + 1} (${cfg.model})…`,
      mode: "generate",
      abortController: abortCtrl,
    });
    try {
      const payload = {
        prompt: $("promptInput").value.trim() || rec.prompt || "",
        llm: cfg,
        title_override: $("titleInput").value.trim() || null,
        lang: $("langSelect").value,
        show_canvas_legend: $("legendChk").checked,
        regenerate_of: rec.id,
      };
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: abortCtrl.signal,
      });
      const body = await res.json();
      if (!res.ok) throw new Error(formatApiError(body, "Regeneration failed"));
      await displayRecord(body);
      await refreshHistory();
      activateOutputTab("compare");
    } catch (e) {
      showStatus(statusEl, e.name === "AbortError" ? "Regeneration cancelled." : e.message, e.name === "AbortError" ? "info" : "err");
    } finally {
      stopLoadingTracker();
      setButtonLoading($("regenerateBtn"), false);
    }
  };
}

init();
