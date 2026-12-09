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

const BUILTIN_MODELS = [
  "gpt-6.2-sol",
  "gpt-6.1-terra",
  "claude-sonnet-5.5",
  "claude-haiku-5.5",
  "deepseek-v4.1-flash",
  "glm-5.3-flash",
];

const MODEL_TAGS = {
  "gpt-6.2-sol": "Flagship",
  "gpt-6.1-terra": "Balanced",
  "claude-sonnet-5.5": "Reasoning",
  "claude-haiku-5.5": "Fast",
  "deepseek-v4.1-flash": "Flash",
  "glm-5.3-flash": "Flash",
};

const state = {
  providerFormat: "openai",
  activePage: "chat",
  envDefaults: null,
  availableModels: [...BUILTIN_MODELS],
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

function showWorkspacePage(page) {
  const isConfig = page === "config";
  state.activePage = isConfig ? "config" : "chat";
  const chatView = $("chatWorkspaceView");
  const cfgView = $("configPageView");
  if (chatView) chatView.classList.toggle("hidden", isConfig);
  if (cfgView) cfgView.classList.toggle("hidden", !isConfig);
  if ($("sidebarConfigBtn")) $("sidebarConfigBtn").classList.toggle("active", isConfig);
  if ($("railConfigBtn")) $("railConfigBtn").classList.toggle("active", isConfig);
}

function closeModelMenu() {
  const menu = $("chatModelMenu");
  const btn = $("chatModelBtn");
  if (menu) menu.classList.add("hidden");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

function selectActiveModel(modelName) {
  if (!modelName) return;
  if ($("modelInput")) $("modelInput").value = modelName;
  syncModelIndicators();
  persistLastConfig();
  closeModelMenu();
}

function renderModelSelectors() {
  const listEl = $("chatModelList");
  const labelEl = $("chatModelLabel");
  const chipsWrap = $("configModelChips");
  const curModel = (($("modelInput") && $("modelInput").value.trim()) || state.availableModels[0] || "gpt-6.2-sol");

  const allModels = [...state.availableModels];
  if (curModel && !allModels.includes(curModel)) {
    allModels.push(curModel);
  }

  if (labelEl) {
    labelEl.textContent = curModel;
  }

  if (listEl) {
    listEl.innerHTML = "";
    for (const m of allModels) {
      const isSelected = m === curModel;
      const opt = document.createElement("button");
      opt.type = "button";
      opt.role = "option";
      opt.className = "chat-model-option" + (isSelected ? " is-selected" : "");
      opt.setAttribute("aria-selected", String(isSelected));
      opt.dataset.model = m;

      const left = document.createElement("span");
      left.className = "chat-model-opt-name";
      left.textContent = m;

      const right = document.createElement("span");
      right.className = "chat-model-opt-right";
      const tagText = MODEL_TAGS[m] || "Custom";
      const tag = document.createElement("span");
      tag.className = "chat-model-opt-tag";
      tag.textContent = tagText;
      right.appendChild(tag);

      if (isSelected) {
        const chk = document.createElement("span");
        chk.className = "chat-model-opt-check";
        chk.innerHTML =
          '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5l3 3 6-6.5"/></svg>';
        right.appendChild(chk);
      }

      opt.append(left, right);
      opt.onclick = () => selectActiveModel(m);
      listEl.appendChild(opt);
    }
  }

  if (chipsWrap) {
    chipsWrap.innerHTML = "";
    for (const m of state.availableModels) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip config-model-chip" + (m === curModel ? " active" : "");
      btn.textContent = m;
      btn.onclick = () => selectActiveModel(m);
      chipsWrap.appendChild(btn);
    }
  }
}

function syncModelIndicators() {
  const rawModel = ($("modelInput") && $("modelInput").value.trim()) || "";
  const fmt = state.providerFormat === "anthropic" ? "Anthropic" : "OpenAI";
  const label = rawModel || `${fmt} model`;
  const sideEl = $("sidebarModelBadge");
  if (sideEl) sideEl.textContent = label;
  renderModelSelectors();
}

function autoResizePrompt() {
  const el = $("promptInput");
  if (!el) return;
  el.style.height = "auto";
  const next = Math.min(Math.max(el.scrollHeight, 38), 168);
  el.style.height = `${next}px`;
}

function updateComposerOptionsBadge() {
  const lbl = $("composerOptsLabel");
  if (!lbl) return;
  const lang = (($("langSelect") && $("langSelect").value) || "en").toUpperCase();
  const hasCustom =
    (($("titleInput") && $("titleInput").value.trim().length > 0) ||
      ($("legendChk") && !$("legendChk").checked) ||
      ($("useEditedSpecChk") && $("useEditedSpecChk").checked));
  lbl.textContent = hasCustom ? `Options · ${lang} •` : `Options · ${lang}`;
}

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
  syncModelIndicators();
}

function setRefineMode(record) {
  state.refineParent = record || null;
  const banner = $("refineBanner");
  const newBtn = $("newDiagramBtn");
  const freshEx = $("freshExamplesRow");
  const refineEx = $("refineExamplesRow");
  const genLbl = $("generateBtnLabel");
  const promptEl = $("promptInput");
  const editedRow = $("editedSpecOptRow");

  if (state.refineParent) {
    const v = state.refineParent.version || 1;
    $("refineVersionBadge").textContent = `v${v}`;
    $("refineBannerText").textContent = `Continuing "${state.refineParent.title}"`;
    banner.classList.remove("hidden");
    if (newBtn) newBtn.classList.remove("hidden");
    freshEx.classList.add("hidden");
    refineEx.classList.remove("hidden");
    if (editedRow) editedRow.classList.remove("hidden");
    if (genLbl) genLbl.textContent = `Update v${v + 1}`;
    if ($("generateBtn")) {
      $("generateBtn").title = `Update to v${v + 1} (Enter)`;
      $("generateBtn").setAttribute("aria-label", `Update to v${v + 1}`);
    }
    promptEl.placeholder =
      `Reply to update v${v} (e.g. "add Redis cache", "move to GCP") — Enter to send, ⌘V to paste image...`;
  } else {
    banner.classList.add("hidden");
    if (newBtn) newBtn.classList.add("hidden");
    // Hide duplicate fresh chips when big welcome hero is visible
    const heroVisible = $("welcomeHero") && !$("welcomeHero").classList.contains("hidden");
    freshEx.classList.toggle("hidden", !!heroVisible);
    refineEx.classList.add("hidden");
    $("useEditedSpecChk").checked = false;
    if (editedRow) editedRow.classList.add("hidden");
    if (genLbl) genLbl.textContent = "Send";
    if ($("generateBtn")) {
      $("generateBtn").title = "Send message (Enter)";
      $("generateBtn").setAttribute("aria-label", "Send message");
    }
    promptEl.placeholder =
      "Describe the architecture you want to build, or paste a diagram image (Enter to send)...";
  }
  updateComposerOptionsBadge();
  updateRefineThisButton();
}

function startNewChat() {
  showWorkspacePage("chat");
  state.currentRecord = null;
  state.lineageItems = [];
  state.showAllChatTurns = false;
  $("resultsSection").classList.add("hidden");
  const thread = $("chatThread");
  if (thread) {
    thread.classList.add("hidden");
    thread.innerHTML = "";
  }
  const hero = $("welcomeHero");
  if (hero) hero.classList.remove("hidden");
  setRefineMode(null);
  $("promptInput").value = "";
  autoResizePrompt();
  state.referenceImages = [];
  renderReferencePreviews();
  document.querySelectorAll(".history-item").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".history-v-pill").forEach((el) => el.classList.remove("is-current"));
  $("promptInput").focus();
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
  const fallbackUrl = (state.envDefaults && state.envDefaults.base_url) || "";
  const baseUrl = $("baseUrlInput").value.trim() || fallbackUrl;
  const selectedChatModel = ($("chatModelLabel") && $("chatModelLabel").textContent.trim()) || "";
  const model =
    $("modelInput").value.trim() ||
    selectedChatModel ||
    (state.envDefaults && state.envDefaults.model) ||
    BUILTIN_MODELS[0];
  if (requireFields) {
    if (!baseUrl) {
      throw new Error("Base URL is required (open AI Config and click 'Load .env' or enter your endpoint URL).");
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
  const userKey = $("apiKeyInput").value;
  const hasServerKey = !!(state.envDefaults && state.envDefaults.has_server_api_key);
  const useServerKey = $("useServerKeyChk").checked || (!userKey.trim() && hasServerKey);
  return {
    provider_format: state.providerFormat,
    base_url: baseUrl,
    api_key: userKey,
    use_server_key: useServerKey,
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
  syncModelIndicators();
}

function persistLastConfig() {
  syncModelIndicators();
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

function scrollContainerTo(container, target) {
  if (!container || !target) return;
  const cRect = container.getBoundingClientRect();
  const tRect = target.getBoundingClientRect();
  const nextTop = container.scrollTop + (tRect.top - cRect.top) - 8;
  container.scrollTo({ top: Math.max(0, nextTop), behavior: "smooth" });
}

function startLoadingTracker({ title, mode = "generate", abortController = null, userPrompt = "" }) {
  stopLoadingTracker();
  const pendingWrap = $("pendingTurn");
  const pendingUserRow = $("pendingUserRow");
  const pendingUserBubble = $("pendingUserBubble");
  const panel = $("loadingPanel");
  const timerEl = $("loadingTimer");
  const cancelBtn = $("cancelGenerateBtn");
  const overlay = $("resultsLoadingOverlay");
  const resultsSec = $("resultsSection");
  const hero = $("welcomeHero");

  state.activeAbortController = abortController;
  $("loadingTitle").textContent = title;
  timerEl.textContent = "0.0s";

  if (hero && !hero.classList.contains("hidden")) {
    hero.classList.add("hidden");
    state.restoreHeroOnStop = true;
  } else {
    state.restoreHeroOnStop = false;
  }

  if (pendingUserRow && pendingUserBubble) {
    const cleanPrompt = (userPrompt || "").trim();
    if (cleanPrompt) {
      pendingUserBubble.textContent = cleanPrompt;
      pendingUserRow.classList.remove("hidden");
    } else {
      pendingUserRow.classList.add("hidden");
    }
  }
  if (pendingWrap) pendingWrap.classList.remove("hidden");
  panel.classList.remove("hidden");
  requestAnimationFrame(() => scrollContainerTo($("chatScrollViewport"), pendingWrap || panel));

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
  const pendingWrap = $("pendingTurn");
  if (pendingWrap) pendingWrap.classList.add("hidden");
  const pendingUserRow = $("pendingUserRow");
  if (pendingUserRow) pendingUserRow.classList.add("hidden");
  if (state.restoreHeroOnStop && !state.currentRecord && $("welcomeHero")) {
    $("welcomeHero").classList.remove("hidden");
  }
  state.restoreHeroOnStop = false;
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

// ---------- word-level diff helpers (for highlighting what changed) ----------
function tokenize(text) {
  return String(text || "").split(/(\s+)/).filter((t) => t.length);
}

function lcsDiff(aTokens, bTokens) {
  const n = aTokens.length;
  const m = bTokens.length;
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = aTokens[i] === bTokens[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const aOut = [];
  const bOut = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (aTokens[i] === bTokens[j]) {
      aOut.push({ t: aTokens[i], c: false });
      bOut.push({ t: bTokens[j], c: false });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      aOut.push({ t: aTokens[i++], c: true });
    } else {
      bOut.push({ t: bTokens[j++], c: true });
    }
  }
  while (i < n) aOut.push({ t: aTokens[i++], c: true });
  while (j < m) bOut.push({ t: bTokens[j++], c: true });
  return { aOut, bOut };
}

function renderTokens(parent, parts, markClass) {
  let buf = "";
  let bufChanged = false;
  const flush = () => {
    if (!buf) return;
    if (bufChanged && buf.trim()) {
      const mk = document.createElement("mark");
      mk.className = markClass;
      mk.textContent = buf;
      parent.appendChild(mk);
    } else {
      parent.appendChild(document.createTextNode(buf));
    }
    buf = "";
  };
  for (const p of parts) {
    const changed = p.c && p.t.trim().length > 0;
    const isSpace = !p.t.trim();
    // whitespace between two changed tokens stays inside the marker
    const eff = isSpace ? bufChanged : changed;
    if (buf && eff !== bufChanged) flush();
    bufChanged = eff;
    buf += p.t;
  }
  flush();
}

// Returns [baseFragmentNode, targetFragmentNode] with highlighted differences
function diffText(baseText, targetText) {
  const baseEl = document.createElement("span");
  const targetEl = document.createElement("span");
  if (baseText === targetText) {
    baseEl.textContent = baseText || "";
    targetEl.textContent = targetText || "";
    return [baseEl, targetEl];
  }
  if (!baseText) {
    renderTokens(targetEl, tokenize(targetText).map((t) => ({ t, c: true })), "diff-add");
    return [baseEl, targetEl];
  }
  if (!targetText) {
    renderTokens(baseEl, tokenize(baseText).map((t) => ({ t, c: true })), "diff-del");
    return [baseEl, targetEl];
  }
  const { aOut, bOut } = lcsDiff(tokenize(baseText), tokenize(targetText));
  renderTokens(baseEl, aOut, "diff-del");
  renderTokens(targetEl, bOut, "diff-add");
  return [baseEl, targetEl];
}

function similarity(a, b) {
  const sa = new Set(tokenize(a).filter((t) => t.trim()));
  const sb = new Set(tokenize(b).filter((t) => t.trim()));
  if (!sa.size || !sb.size) return 0;
  let inter = 0;
  sa.forEach((t) => sb.has(t) && inter++);
  return inter / (sa.size + sb.size - inter);
}

// Pair list items between versions: [{base, target}] (either may be null)
function pairItems(baseList, targetList) {
  const pairs = [];
  const usedBase = new Set();
  const matchedTarget = targetList.map((t) => {
    const exact = baseList.findIndex((b, i) => !usedBase.has(i) && b === t);
    if (exact >= 0) usedBase.add(exact);
    return exact;
  });
  targetList.forEach((t, ti) => {
    if (matchedTarget[ti] >= 0) {
      pairs.push({ base: baseList[matchedTarget[ti]], target: t, bi: matchedTarget[ti], ti });
      return;
    }
    let best = -1;
    let bestScore = 0.35;
    baseList.forEach((b, i) => {
      if (usedBase.has(i)) return;
      const sc = similarity(b, t);
      if (sc > bestScore) {
        bestScore = sc;
        best = i;
      }
    });
    if (best >= 0) usedBase.add(best);
    pairs.push({ base: best >= 0 ? baseList[best] : null, target: t, bi: best, ti });
  });
  baseList.forEach((b, i) => {
    if (!usedBase.has(i)) pairs.push({ base: b, target: null, bi: i, ti: -1 });
  });
  return pairs;
}

// role: "base" | "target"; other: the opposite side's payload
function buildExplainNode(side, other, role) {
  const wrap = document.createDocumentFragment();
  const pick = (pair) => (role === "base" ? pair[0] : pair[1]);
  const addLabel = (label) => {
    const h = document.createElement("div");
    h.className = "explain-label";
    h.textContent = label;
    wrap.appendChild(h);
  };
  const textBlock = (field) => {
    const mine = side[field] || "";
    const theirs = (other && other[field]) || "";
    const p = document.createElement("p");
    p.className = "explain-text";
    if (!other) {
      p.textContent = mine;
    } else {
      const pair = role === "base" ? diffText(mine, theirs) : diffText(theirs, mine);
      p.appendChild(pick(pair));
    }
    return p;
  };
  const listBlock = (field) => {
    const mine = side[field] || [];
    const theirs = (other && other[field]) || [];
    const ul = document.createElement("ul");
    ul.className = "explain-list";
    if (!other) {
      mine.forEach((t) => {
        const li = document.createElement("li");
        li.textContent = t;
        ul.appendChild(li);
      });
      return ul;
    }
    const baseL = role === "base" ? mine : theirs;
    const targetL = role === "base" ? theirs : mine;
    const pairs = pairItems(baseL, targetL);
    const ordered = role === "base"
      ? pairs.filter((p) => p.base !== null).sort((x, y) => x.bi - y.bi)
      : pairs.filter((p) => p.target !== null).sort((x, y) => x.ti - y.ti);
    for (const p of ordered) {
      const li = document.createElement("li");
      if (p.base !== null && p.target !== null) {
        const [bN, tN] = diffText(p.base, p.target);
        li.appendChild(role === "base" ? bN : tN);
      } else {
        const mk = document.createElement("mark");
        mk.className = role === "base" ? "diff-del" : "diff-add";
        mk.textContent = role === "base" ? p.base : p.target;
        li.appendChild(mk);
      }
      if (field === "key_flows") {
        const idx = role === "base" ? p.bi : p.ti;
        const rs = side.flow_reasons || [];
        if (idx >= 0 && rs[idx]) {
          const w = document.createElement("div");
          w.className = "flow-why";
          const b = document.createElement("b");
          b.textContent = "Why: ";
          w.append(b, document.createTextNode(rs[idx]));
          li.appendChild(w);
        }
      }
      ul.appendChild(li);
    }
    return ul;
  };

  // stats: bold when the number changed
  const stats = side.stats || {};
  const ostats = (other && other.stats) || null;
  const statLine = document.createElement("div");
  statLine.className = "explain-stats";
  [["nodes", "components"], ["groups", "groups"], ["edges", "connections"]].forEach(([k, label], idx) => {
    if (idx) statLine.appendChild(document.createTextNode(" · "));
    const span = document.createElement("span");
    span.textContent = `${stats[k] ?? 0} ${label}`;
    if (ostats && (ostats[k] ?? 0) !== (stats[k] ?? 0)) span.className = "stat-changed";
    statLine.appendChild(span);
  });
  wrap.appendChild(statLine);

  if (side.business_summary) {
    addLabel("In plain words");
    wrap.appendChild(textBlock("business_summary"));
  }
  if (side.architecture_summary) {
    addLabel("Architecture explanation");
    wrap.appendChild(textBlock("architecture_summary"));
  }

  // Tech stack (components grouped by boundary), highlighting new / removed
  const comps = side.components || [];
  if (comps.length) {
    addLabel("Tech stack");
    const otherNames = new Set(((other && other.components) || []).map((c) => c.name));
    const byGroup = new Map();
    comps.forEach((c) => {
      const g = c.group || "Other";
      if (!byGroup.has(g)) byGroup.set(g, []);
      byGroup.get(g).push(c);
    });
    const stack = document.createElement("div");
    stack.className = "stack-list";
    byGroup.forEach((items, g) => {
      const gh = document.createElement("div");
      gh.className = "stack-group";
      gh.textContent = g;
      stack.appendChild(gh);
      items.forEach((c) => {
        const row = document.createElement("div");
        row.className = "stack-item";
        const name = document.createElement("span");
        name.className = "stack-name";
        name.textContent = c.name;
        const isNew = other && !otherNames.has(c.name);
        if (isNew) {
          name.classList.add(role === "base" ? "diff-del" : "diff-add");
        }
        row.appendChild(name);
        if (c.role) {
          const r = document.createElement("span");
          r.className = "stack-role";
          r.textContent = c.role;
          row.appendChild(r);
        }
        if (c.description) {
          const d = document.createElement("div");
          d.className = "stack-desc";
          d.textContent = c.description;
          row.appendChild(d);
        }
        if (c.reason) {
          const w = document.createElement("div");
          w.className = "stack-why";
          const b = document.createElement("b");
          b.textContent = "Why: ";
          w.append(b, document.createTextNode(c.reason));
          row.appendChild(w);
        }
        stack.appendChild(row);
      });
    });
    wrap.appendChild(stack);
  }

  if (side.key_flows && side.key_flows.length) {
    addLabel("Key flows");
    wrap.appendChild(listBlock("key_flows"));
  }
  if (side.reasoning) {
    addLabel("AI reasoning");
    wrap.appendChild(textBlock("reasoning"));
  }
  if (side.change_notes && side.change_notes.length) {
    addLabel("Decisions / changes");
    wrap.appendChild(listBlock("change_notes"));
  }
  if (!side.architecture_summary && !side.reasoning && !comps.length) {
    const n = document.createElement("div");
    n.className = "empty-note";
    n.textContent = "No explanation stored for this version.";
    wrap.appendChild(n);
  }
  return wrap;
}

function renderOverview(rec) {
  const el = $("overviewContent");
  const spec = rec.spec || {};
  el.innerHTML = "";
  const section = (title, node) => {
    const h = document.createElement("h3");
    h.className = "overview-h";
    h.textContent = title;
    el.append(h, node);
  };
  const p = (text) => {
    const x = document.createElement("p");
    x.className = "explain-text";
    x.textContent = text;
    return x;
  };
  const plain = spec.business_summary || spec.lede || spec.architecture_summary;
  if (plain) section("In plain words", p(plain));
  if (spec.architecture_summary && spec.business_summary) section("How it works", p(spec.architecture_summary));

  const groups = new Map((spec.groups || []).map((g) => [g.id, g.label]));
  const byGroup = new Map();
  for (const n of spec.nodes || []) {
    const g = groups.get(n.group_id) || "Other components";
    if (!byGroup.has(g)) byGroup.set(g, []);
    byGroup.get(g).push(n);
  }
  const grid = document.createElement("div");
  grid.className = "overview-groups";
  byGroup.forEach((nodes, g) => {
    const card = document.createElement("div");
    card.className = "overview-card";
    const h = document.createElement("div");
    h.className = "overview-card-title";
    h.textContent = g;
    card.appendChild(h);
    nodes.forEach((n) => {
      const row = document.createElement("div");
      row.className = "stack-item";
      const name = document.createElement("span");
      name.className = "stack-name";
      name.textContent = n.name;
      row.appendChild(name);
      if (n.role) {
        const r = document.createElement("span");
        r.className = "stack-role";
        r.textContent = n.role;
        row.appendChild(r);
      }
      if (n.description) {
        const d = document.createElement("div");
        d.className = "stack-desc";
        d.textContent = n.description;
        row.appendChild(d);
      }
      if (n.reason) {
        const w = document.createElement("div");
        w.className = "stack-why";
        const b = document.createElement("b");
        b.textContent = "Why: ";
        w.append(b, document.createTextNode(n.reason));
        row.appendChild(w);
      }
      card.appendChild(row);
    });
    grid.appendChild(card);
  });
  section(`Tech stack (${(spec.nodes || []).length} components)`, grid);

  if ((spec.key_flows || []).length) {
    section("Key flows and why", flowReasonList(spec));
  }
  if (spec.reasoning) section("Why the AI designed it this way", p(spec.reasoning));
}

async function explainRecord(rec, btn) {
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
  setButtonLoading(btn, true, "Explaining…");
  try {
    const res = await fetch(`/api/generations/${encodeURIComponent(rec.id)}/explain`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ llm: cfg }),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(formatApiError(body, "Explain failed"));
    await displayRecord(body);
  } catch (e) {
    showStatus(statusEl, e.message, "err");
  } finally {
    setButtonLoading(btn, false);
  }
}

function flowReasonList(spec) {
  const ul = document.createElement("ul");
  ul.className = "explain-list flow-list";
  const reasons = spec.flow_reasons || [];
  (spec.key_flows || []).forEach((f, i) => {
    const li = document.createElement("li");
    const t = document.createElement("div");
    t.className = "flow-text";
    t.textContent = f;
    li.appendChild(t);
    if (reasons[i]) {
      const w = document.createElement("div");
      w.className = "flow-why";
      const b = document.createElement("b");
      b.textContent = "Why: ";
      w.append(b, document.createTextNode(reasons[i]));
      li.appendChild(w);
    }
    ul.appendChild(li);
  });
  return ul;
}

function renderReasoningCard(rec) {
  const card = $("reasoningCard");
  const spec = rec.spec || {};
  const notes = spec.change_notes || [];
  card.innerHTML = "";
  card.classList.remove("hidden");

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

  const hasAny = spec.reasoning || notes.length || (spec.flow_reasons || []).length;
  if (!hasAny) {
    const p = document.createElement("p");
    p.className = "explain-text";
    p.textContent =
      "This version has no explanation yet. Generate one to see why the architecture and each flow are designed this way, in plain language.";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-primary btn-compact";
    btn.textContent = "Explain this design";
    btn.onclick = () => explainRecord(rec, btn);
    card.append(p, btn);
    return;
  }

  const addLabel = (txt) => {
    const l = document.createElement("div");
    l.className = "explain-label";
    l.textContent = txt;
    card.appendChild(l);
  };
  if (spec.reasoning) {
    const p = document.createElement("p");
    p.className = "explain-text";
    p.textContent = spec.reasoning;
    card.appendChild(p);
  }
  if (notes.length) {
    addLabel(rec.parent_id ? "What changed and why" : "Key decisions");
    const ul = document.createElement("ul");
    ul.className = "explain-list";
    for (const n of notes) {
      const li = document.createElement("li");
      li.textContent = n;
      ul.appendChild(li);
    }
    card.appendChild(ul);
  }
  if ((spec.key_flows || []).length && (spec.flow_reasons || []).length) {
    addLabel("Why each flow works this way");
    card.appendChild(flowReasonList(spec));
  }
  const refresh = document.createElement("button");
  refresh.type = "button";
  refresh.className = "btn btn-ghost btn-compact";
  refresh.textContent = "Re-generate explanation";
  refresh.onclick = () => explainRecord(rec, refresh);
  card.appendChild(refresh);
}

function activateOutputTab(tabName) {
  const cur = document.querySelector(".tab.active");
  if (cur && cur.dataset.tab !== tabName) state.prevTab = cur.dataset.tab;
  const jb = $("jumpCompareBtn");
  if (jb) jb.textContent = tabName === "compare" ? "Back to single view" : "Compare side-by-side";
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
    document.querySelectorAll(".compare-card").forEach((c) => c.classList.toggle("is-dark-preview", isDark));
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

    $("compareBaseExplain").replaceChildren(buildExplainNode(data.base, data.target, "base"));
    $("compareTargetExplain").replaceChildren(buildExplainNode(data.target, data.base, "target"));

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
      state.currentRecord.parent_id &&
      baseId === state.currentRecord.parent_id &&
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

function populateCompareSelectors(rec, items) {
  const emptyNote = $("compareEmptyNote");
  const content = $("compareContent");
  const baseSel = $("compareBaseSelect");
  const targetSel = $("compareTargetSelect");
  const compareTab = document.querySelector('.tab[data-tab="compare"]');

  const lineage = items || [];
  if (lineage.length < 2) {
    if (compareTab) {
      if (compareTab.classList.contains("active")) {
        activateOutputTab("html");
      }
      compareTab.classList.add("hidden");
    }
    baseSel.innerHTML = "";
    targetSel.innerHTML = "";
    emptyNote.classList.remove("hidden");
    content.classList.add("hidden");
    return;
  }

  if (compareTab) compareTab.classList.remove("hidden");
  emptyNote.classList.add("hidden");
  content.classList.remove("hidden");

  const fill = (sel) => {
    sel.innerHTML = "";
    for (const item of lineage) {
      const opt = document.createElement("option");
      opt.value = item.id;
      opt.textContent = `v${item.version || 1} — ${item.title}`;
      sel.appendChild(opt);
    }
  };
  fill(baseSel);
  fill(targetSel);

  const defaultBase =
    (rec.parent_id && lineage.some((i) => i.id === rec.parent_id) && rec.parent_id) ||
    (lineage.find((i) => i.id !== rec.id) || lineage[0]).id;
  baseSel.value = defaultBase;
  targetSel.value = rec.id;

  loadComparison(baseSel.value, targetSel.value);
}

function renderChatThread(rec, lineageItems) {
  const thread = $("chatThread");
  if (!thread) return;
  const items =
    lineageItems && lineageItems.length > 0
      ? lineageItems
      : [
          {
            id: rec.id,
            version: rec.version || 1,
            parent_id: rec.parent_id,
            title: rec.title,
            prompt: rec.prompt,
            model: rec.model,
            diff_headline: (rec.diff_from_parent && rec.diff_from_parent.headline) || "",
            summary:
              (rec.spec &&
                (rec.spec.reasoning ||
                  rec.spec.business_summary ||
                  rec.spec.lede ||
                  rec.spec.architecture_summary)) ||
              "",
            change_notes: (rec.spec && rec.spec.change_notes) || [],
            reference_images: rec.reference_images || [],
            stats: {
              nodes: (rec.spec && rec.spec.nodes && rec.spec.nodes.length) || 0,
              groups: (rec.spec && rec.spec.groups && rec.spec.groups.length) || 0,
              edges: (rec.spec && rec.spec.edges && rec.spec.edges.length) || 0,
            },
          },
        ];

  thread.innerHTML = "";
  thread.classList.remove("hidden");

  const MAX_RECENT = 3;
  const shouldCollapseOlder = items.length > MAX_RECENT && !state.showAllChatTurns;
  let visibleStart = shouldCollapseOlder ? items.length - MAX_RECENT : 0;
  // Always keep currently viewed version visible
  const activeIdx = items.findIndex((it) => it.id === rec.id);
  if (activeIdx !== -1 && activeIdx < visibleStart) {
    visibleStart = activeIdx;
  }

  if (visibleStart > 0) {
    const moreBtn = document.createElement("button");
    moreBtn.type = "button";
    moreBtn.className = "chat-show-older-btn";
    moreBtn.textContent = `Show ${visibleStart} earlier ${visibleStart === 1 ? "turn" : "turns"} (v1–v${items[visibleStart - 1].version})`;
    moreBtn.onclick = () => {
      state.showAllChatTurns = true;
      renderChatThread(rec, items);
    };
    thread.appendChild(moreBtn);
  }

  for (let idx = visibleStart; idx < items.length; idx++) {
    const item = items[idx];
    const isCurrent = item.id === rec.id;
    const prevItem = idx > 0 ? items[idx - 1] : null;

    // 1. User message bubble
    const userRow = document.createElement("div");
    userRow.className = "chat-row chat-row-user";
    const userBubble = document.createElement("div");
    userBubble.className = "chat-bubble chat-bubble-user";
    const promptTxt = document.createElement("div");
    promptTxt.className = "chat-user-text";
    promptTxt.textContent = item.prompt || "Architecture diagram from reference image";
    userBubble.appendChild(promptTxt);

    if (item.reference_images && item.reference_images.length > 0) {
      const refsWrap = document.createElement("div");
      refsWrap.className = "chat-user-refs";
      for (const r of item.reference_images) {
        if (!r || !r.url) continue;
        const thumb = document.createElement("img");
        thumb.className = "chat-ref-thumb";
        thumb.src = r.url;
        thumb.alt = r.name || "Reference image";
        thumb.title = `${r.name || "Reference"} — click to zoom`;
        refsWrap.appendChild(thumb);
      }
      if (refsWrap.childElementCount > 0) userBubble.appendChild(refsWrap);
    }
    userRow.appendChild(userBubble);
    thread.appendChild(userRow);

    // 2. Assistant (Horus) response card
    const aiRow = document.createElement("div");
    aiRow.className = "chat-row chat-row-ai" + (isCurrent ? " is-selected" : "");

    const avatar = document.createElement("div");
    avatar.className = "chat-ai-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML =
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5C6.8 5.2 13.8 4.8 20.5 7.2"/><path d="M3.5 12C6.2 9.2 10 8.5 13.5 9.2C16.8 9.9 19 11.2 21 12C18.5 14 15.2 15.2 11.5 15.2C8 15.2 5.4 14 3.5 12Z"/><circle cx="11.5" cy="12" r="2.1" fill="currentColor" stroke="none"/><path d="M11.5 15.2V20.5"/><path d="M14.8 14.8C16.2 16.4 17 18.8 15.6 20.2"/></svg>';

    const aiBubble = document.createElement("div");
    aiBubble.className = "chat-bubble chat-bubble-ai";

    const head = document.createElement("div");
    head.className = "chat-ai-head";
    const vPill = document.createElement("span");
    vPill.className = isCurrent ? "pill pill-ink" : "pill";
    vPill.textContent = `v${item.version}`;
    const titleSpan = document.createElement("span");
    titleSpan.className = "chat-ai-title";
    titleSpan.textContent = item.title;
    head.append(vPill, titleSpan);

    if (item.diff_headline) {
      const diffBadge = document.createElement("span");
      diffBadge.className = "chat-diff-tag";
      diffBadge.textContent = item.diff_headline;
      head.appendChild(diffBadge);
    }
    if (item.stats && item.stats.nodes) {
      const statSpan = document.createElement("span");
      statSpan.className = "chat-stat-meta";
      statSpan.textContent = `${item.stats.nodes} components · ${item.stats.edges} flows`;
      head.appendChild(statSpan);
    }
    aiBubble.appendChild(head);

    if (item.summary) {
      const sumP = document.createElement("p");
      sumP.className = "chat-ai-summary";
      sumP.textContent = item.summary;
      aiBubble.appendChild(sumP);
    }

    if (item.change_notes && item.change_notes.length > 0) {
      const ul = document.createElement("ul");
      ul.className = "chat-ai-notes";
      item.change_notes.slice(0, 3).forEach((note) => {
        const li = document.createElement("li");
        li.textContent = note;
        ul.appendChild(li);
      });
      aiBubble.appendChild(ul);
    }

    const actions = document.createElement("div");
    actions.className = "chat-ai-actions";
    if (isCurrent) {
      const activeTag = document.createElement("span");
      activeTag.className = "chat-turn-active-tag";
      activeTag.textContent = "● Viewing on canvas";
      actions.appendChild(activeTag);
    } else {
      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "chat-action-chip";
      openBtn.textContent = `View v${item.version} diagram`;
      openBtn.onclick = () => openGenerationById(item.id);
      actions.appendChild(openBtn);
    }

    if (prevItem) {
      const cmpBtn = document.createElement("button");
      cmpBtn.type = "button";
      cmpBtn.className = "chat-action-chip";
      cmpBtn.textContent = `⇄ Compare v${prevItem.version} → v${item.version}`;
      cmpBtn.onclick = async () => {
        if (!state.currentRecord || state.currentRecord.id !== item.id) {
          await openGenerationById(item.id);
        }
        const bSel = $("compareBaseSelect");
        const tSel = $("compareTargetSelect");
        if (bSel && tSel) {
          bSel.value = prevItem.id;
          tSel.value = item.id;
          await loadComparison(prevItem.id, item.id);
        }
        activateOutputTab("compare");
        scrollContainerTo($("chatScrollViewport"), $("resultsSection"));
      };
      actions.appendChild(cmpBtn);
    }

    aiBubble.appendChild(actions);
    aiRow.append(avatar, aiBubble);
    thread.appendChild(aiRow);
  }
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
      renderChatThread(rec, []);
      populateCompareSelectors(rec, []);
      return;
    }
    const data = await res.json();
    const items = data.items || [];
    state.lineageItems = items;
    renderChatThread(rec, items);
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
    renderChatThread(rec, []);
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
  showWorkspacePage("chat");
  state.currentRecord = rec;
  const hero = $("welcomeHero");
  if (hero) hero.classList.add("hidden");
  const expDd = $("exportDropdown");
  if (expDd) expDd.open = false;
  $("resultsSection").classList.remove("hidden");
  $("resultTitle").textContent = rec.title;
  $("resultMeta").textContent = `v${rec.version || 1} · ${rec.model}`;
  setRefineMode(rec);
  renderDiffSummaryCard(rec);
  renderReasoningCard(rec);
  renderOverview(rec);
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

  const curRoot = rec.root_id || rec.id;
  document.querySelectorAll(".history-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.rootId === curRoot || el.dataset.id === rec.id);
  });
  document.querySelectorAll(".history-v-pill").forEach((el) => {
    el.classList.toggle("is-current", el.dataset.id === rec.id);
  });
}

async function refreshHistory() {
  const res = await fetch("/api/generations");
  const data = await res.json();
  const list = $("historyList");
  list.innerHTML = "";
  if (!data.items || data.items.length === 0) {
    list.innerHTML = '<div class="empty-note">No conversations yet.</div>';
    return;
  }

  // Group generations into chat threads by root_id (preserving newest-first thread order)
  const threadsMap = new Map();
  for (const item of data.items) {
    const rootId = item.root_id || item.id;
    if (!threadsMap.has(rootId)) {
      threadsMap.set(rootId, []);
    }
    threadsMap.get(rootId).push(item);
  }

  for (const [rootId, versions] of threadsMap.entries()) {
    const asc = [...versions].sort((a, b) => (a.version || 1) - (b.version || 1));
    const latest = asc[asc.length - 1];
    const isThreadActive =
      state.currentRecord &&
      ((state.currentRecord.root_id || state.currentRecord.id) === rootId ||
        versions.some((v) => v.id === state.currentRecord.id));

    const row = document.createElement("div");
    row.className = "history-item" + (isThreadActive ? " active" : "");
    row.dataset.id = latest.id;
    row.dataset.rootId = rootId;

    const top = document.createElement("div");
    top.className = "history-top-row";

    const title = document.createElement("div");
    title.className = "history-title";
    title.textContent = latest.title;

    const activeVerInThread =
      (isThreadActive && state.currentRecord && versions.find((v) => v.id === state.currentRecord.id)) ||
      latest;

    const del = document.createElement("button");
    del.type = "button";
    del.className = "history-del-btn";
    del.textContent = "×";
    del.title = `Delete v${activeVerInThread.version || 1}`;
    del.setAttribute("aria-label", `Delete v${activeVerInThread.version || 1}`);
    del.onclick = async (ev) => {
      ev.stopPropagation();
      const targetId =
        state.currentRecord && versions.some((v) => v.id === state.currentRecord.id)
          ? state.currentRecord.id
          : latest.id;
      await fetch(`/api/generations/${encodeURIComponent(targetId)}`, { method: "DELETE" });
      const remaining = versions.filter((v) => v.id !== targetId);
      if (state.currentRecord && state.currentRecord.id === targetId) {
        if (remaining.length > 0) {
          await openGenerationById(remaining[remaining.length - 1].id);
        } else {
          startNewChat();
        }
      } else if (state.currentRecord) {
        loadLineage(state.currentRecord);
      }
      await refreshHistory();
    };

    top.append(title, del);

    const bottom = document.createElement("div");
    bottom.className = "history-bottom-row";

    const vGroup = document.createElement("div");
    vGroup.className = "history-v-group";
    for (const v of asc) {
      const vp = document.createElement("button");
      vp.type = "button";
      vp.className =
        "history-v-pill" +
        (state.currentRecord && state.currentRecord.id === v.id ? " is-current" : "");
      vp.dataset.id = v.id;
      vp.textContent = `v${v.version || 1}`;
      vp.title = `Open v${v.version || 1} — ${v.title}`;
      vp.onclick = async (ev) => {
        ev.stopPropagation();
        await openGenerationById(v.id);
      };
      vGroup.appendChild(vp);
    }

    const meta = document.createElement("span");
    meta.className = "history-meta";
    meta.textContent = latest.model || latest.provider_format || "";

    bottom.append(vGroup, meta);
    row.append(top, bottom);

    row.onclick = async () => {
      await openGenerationById(latest.id);
    };

    list.appendChild(row);
  }
}

async function init() {
  $("navNewDiagramBtn").onclick = startNewChat;
  if ($("sidebarNewChatBtn")) $("sidebarNewChatBtn").onclick = startNewChat;
  if ($("railNewChatBtn")) $("railNewChatBtn").onclick = startNewChat;
  if ($("brandHomeLink")) {
    $("brandHomeLink").onclick = (ev) => {
      ev.preventDefault();
      showWorkspacePage("chat");
    };
  }
  if ($("sidebarConfigBtn")) {
    $("sidebarConfigBtn").onclick = () =>
      showWorkspacePage(state.activePage === "config" ? "chat" : "config");
  }
  if ($("railConfigBtn")) {
    $("railConfigBtn").onclick = () =>
      showWorkspacePage(state.activePage === "config" ? "chat" : "config");
  }
  if ($("backToChatBtn")) {
    $("backToChatBtn").onclick = () => showWorkspacePage("chat");
  }
  $("modelInput").addEventListener("input", () => {
    syncModelIndicators();
    persistLastConfig();
  });
  if ($("chatModelBtn") && $("chatModelMenu")) {
    $("chatModelBtn").onclick = (ev) => {
      ev.stopPropagation();
      const willOpen = $("chatModelMenu").classList.contains("hidden");
      $("chatModelMenu").classList.toggle("hidden", !willOpen);
      $("chatModelBtn").setAttribute("aria-expanded", String(willOpen));
    };
  }
  if ($("chatModelConfigLink")) {
    $("chatModelConfigLink").onclick = () => {
      closeModelMenu();
      showWorkspacePage("config");
    };
  }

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
    $("toggleKeyBtn").title = isPass ? "Hide API key" : "Show API key";
    $("toggleKeyBtn").setAttribute("aria-label", isPass ? "Hide API key" : "Show API key");
    $("toggleKeyBtn").innerHTML = isPass
      ? '<svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3l14 14M8.5 8.5a2.2 2.2 0 0 0 3 3M5.2 5.9C3.2 7.3 2 10 2 10s3.2 5.5 8 5.5c1.5 0 2.8-.4 4-.9M11.5 4.7c3.9.6 6.5 5.3 6.5 5.3s-.7 1.3-2 2.6"/></svg>'
      : '<svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M2 10s3.2-5.5 8-5.5S18 10 18 10s-3.2 5.5-8 5.5S2 10 2 10Z"/><circle cx="10" cy="10" r="2.2"/></svg>';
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
    state.envDefaults = envDefaults;
    if (Array.isArray(envDefaults.available_models) && envDefaults.available_models.length > 0) {
      const merged = [...BUILTIN_MODELS];
      for (const m of envDefaults.available_models) {
        if (m && !merged.includes(m)) merged.push(m);
      }
      state.availableModels = merged;
    }
    applyLLMConfigToForm(envDefaults);
    $("serverKeyStatus").textContent = envDefaults.has_server_api_key ? "(configured & active)" : "(empty)";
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
        if (!saved.api_key && envDefaults && envDefaults.has_server_api_key) {
          saved.use_server_key = true;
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

  document.querySelectorAll("[data-example]").forEach((btn) => {
    btn.onclick = () => {
      $("promptInput").value = EXAMPLES[btn.dataset.example] || "";
      autoResizePrompt();
      $("promptInput").focus();
    };
  });
  document.querySelectorAll(".chip[data-refine-example]").forEach((btn) => {
    btn.onclick = () => {
      $("promptInput").value = btn.dataset.refineExample || "";
      autoResizePrompt();
      $("promptInput").focus();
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

  $("newDiagramBtn").onclick = startNewChat;
  $("refineThisBtn").onclick = () => {
    if (state.currentRecord) {
      setRefineMode(state.currentRecord);
      $("promptInput").focus();
    }
  };

  // Auto-expanding chat textarea + Enter to send (Shift+Enter for newline)
  promptInput.addEventListener("input", autoResizePrompt);
  promptInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
      ev.preventDefault();
      if (!$("generateBtn").disabled) {
        $("generateBtn").click();
      }
    }
  });

  // Options popover (Language, Title override, Legend, Edited Spec)
  const optsBtn = $("composerOptsBtn");
  const optsPop = $("composerOptsPopover");
  if (optsBtn && optsPop) {
    optsBtn.onclick = (ev) => {
      ev.stopPropagation();
      const willOpen = optsPop.classList.contains("hidden");
      optsPop.classList.toggle("hidden", !willOpen);
      optsBtn.setAttribute("aria-expanded", String(willOpen));
    };
    ["langSelect", "titleInput", "legendChk", "useEditedSpecChk"].forEach((id) => {
      const el = $(id);
      if (el) {
        el.addEventListener("change", updateComposerOptionsBadge);
        el.addEventListener("input", updateComposerOptionsBadge);
      }
    });
    updateComposerOptionsBadge();
  }

  document.addEventListener("click", (ev) => {
    if (optsPop && !optsPop.classList.contains("hidden")) {
      if (!ev.target.closest(".chat-opts-wrap")) {
        optsPop.classList.add("hidden");
        if (optsBtn) optsBtn.setAttribute("aria-expanded", "false");
      }
    }
    if (!ev.target.closest("#chatModelWrap")) {
      closeModelMenu();
    }
    const expDd = $("exportDropdown");
    if (expDd && expDd.open && !ev.target.closest("#exportDropdown")) {
      expDd.open = false;
    }
  });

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
      userPrompt: promptVal,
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
      autoResizePrompt();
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
    tab.onclick = () => {
      // clicking Compare again switches comparison off
      if (tab.dataset.tab === "compare" && tab.classList.contains("active")) {
        activateOutputTab(state.prevTab && state.prevTab !== "compare" ? state.prevTab : "html");
      } else {
        activateOutputTab(tab.dataset.tab);
      }
    };
  });

  const leaveCompare = () =>
    activateOutputTab(state.prevTab && state.prevTab !== "compare" ? state.prevTab : "html");
  $("jumpCompareBtn").onclick = () => {
    const active = document.querySelector(".tab.active");
    if (active && active.dataset.tab === "compare") leaveCompare();
    else activateOutputTab("compare");
  };
  $("closeCompareBtn").onclick = leaveCompare;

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
    const btn = $("previewThemeToggleBtn");
    btn.title = state.previewDark ? "Switch preview to Light" : "Switch preview to Dark";
    btn.setAttribute("aria-label", btn.title);
    btn.innerHTML = state.previewDark
      ? '<svg width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M16.2 12.6A6.8 6.8 0 0 1 7.4 3.8a6.8 6.8 0 1 0 8.8 8.8Z"/></svg>'
      : '<svg width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="10" cy="10" r="3.5"/><path d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M4.7 15.3l1.4-1.4M13.9 6.1l1.4-1.4"/></svg>';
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
  let layoutAnimTimer = null;
  const applySidebar = (collapsed, animate = false) => {
    const grid = $("workspaceGrid");
    if (animate) {
      grid.classList.remove("layout-anim");
      void grid.offsetWidth;
      grid.classList.add("layout-anim");
      clearTimeout(layoutAnimTimer);
      layoutAnimTimer = setTimeout(() => grid.classList.remove("layout-anim"), 300);
    }
    grid.classList.toggle("sidebar-collapsed", collapsed);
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
    applySidebar(!$("workspaceGrid").classList.contains("sidebar-collapsed"), true);
  if ($("railChatsBtn")) {
    $("railChatsBtn").onclick = () => {
      showWorkspacePage("chat");
      applySidebar(false, true);
    };
  }
  setRefineMode(state.refineParent);
  syncModelIndicators();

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
      userPrompt: $("promptInput").value.trim() || `↻ Regenerate: ${rec.prompt || rec.title}`,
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

// ---------- Image lightbox (zoom + pan, no new tab) ----------
(function setupLightbox() {
  const box = document.getElementById("lightbox");
  const stage = document.getElementById("lightboxStage");
  const img = document.getElementById("lightboxImg");
  const levelBtn = document.getElementById("lbZoomLevel");
  const view = { scale: 1, x: 0, y: 0, fit: 1 };
  let raf = 0;
  let lastFocus = null;

  const paint = () => {
    raf = 0;
    img.style.transform = `translate3d(${view.x}px, ${view.y}px, 0) scale(${view.scale})`;
    levelBtn.textContent = `${Math.round((view.scale / view.fit) * 100)}%`;
  };
  const schedule = () => {
    if (!raf) raf = requestAnimationFrame(paint);
  };
  const fit = () => {
    const sw = stage.clientWidth;
    const sh = stage.clientHeight;
    const iw = img.naturalWidth || 1;
    const ih = img.naturalHeight || 1;
    view.fit = Math.min(sw / iw, sh / ih, 1) * 0.96;
    view.scale = view.fit;
    view.x = (sw - iw * view.scale) / 2;
    view.y = (sh - ih * view.scale) / 2;
    schedule();
  };
  const zoomAt = (factor, cx, cy) => {
    const next = Math.min(Math.max(view.scale * factor, view.fit * 0.5), 12);
    const k = next / view.scale;
    view.x = cx - (cx - view.x) * k;
    view.y = cy - (cy - view.y) * k;
    view.scale = next;
    schedule();
  };
  const center = () => [stage.clientWidth / 2, stage.clientHeight / 2];

  const open = (src, title) => {
    lastFocus = document.activeElement;
    document.getElementById("lightboxTitle").textContent = title || "";
    box.classList.remove("hidden");
    requestAnimationFrame(() => box.classList.add("open"));
    document.body.classList.add("no-scroll");
    img.onload = fit;
    img.src = src;
    if (img.complete && img.naturalWidth) fit();
    document.getElementById("lbClose").focus();
  };
  const close = () => {
    box.classList.remove("open");
    document.body.classList.remove("no-scroll");
    setTimeout(() => {
      if (!box.classList.contains("open")) {
        box.classList.add("hidden");
        img.removeAttribute("src");
      }
    }, 180);
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  };

  document.addEventListener("click", (ev) => {
    const a = ev.target.closest(".compare-card > a, #tab-png .preview-box img, .chat-ref-thumb, #lightboxTrigger");
    if (!a) return;
    ev.preventDefault();
    const image = a.tagName === "IMG" ? a : a.querySelector("img");
    if (!image || !image.src) return;
    const card = a.closest(".compare-card");
    const title = card
      ? `${card.querySelector(".pill").textContent} — ${card.querySelector(".compare-card-title").textContent}`
      : (a.closest(".preview-box")?.querySelector(".preview-label")?.textContent || "");
    open(image.src.split("?")[0], title);
  });

  stage.addEventListener(
    "wheel",
    (ev) => {
      ev.preventDefault();
      const r = stage.getBoundingClientRect();
      const factor = Math.exp(-ev.deltaY * (ev.ctrlKey ? 0.01 : 0.0018));
      zoomAt(factor, ev.clientX - r.left, ev.clientY - r.top);
    },
    { passive: false }
  );

  const pointers = new Map();
  let pinchDist = 0;
  stage.addEventListener("pointerdown", (ev) => {
    stage.setPointerCapture(ev.pointerId);
    pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    stage.classList.add("grabbing");
    if (pointers.size === 2) {
      const [p1, p2] = [...pointers.values()];
      pinchDist = Math.hypot(p1.x - p2.x, p1.y - p2.y);
    }
  });
  stage.addEventListener("pointermove", (ev) => {
    const prev = pointers.get(ev.pointerId);
    if (!prev) return;
    const cur = { x: ev.clientX, y: ev.clientY };
    pointers.set(ev.pointerId, cur);
    if (pointers.size === 2) {
      const [p1, p2] = [...pointers.values()];
      const d = Math.hypot(p1.x - p2.x, p1.y - p2.y);
      if (pinchDist) {
        const r = stage.getBoundingClientRect();
        zoomAt(d / pinchDist, (p1.x + p2.x) / 2 - r.left, (p1.y + p2.y) / 2 - r.top);
      }
      pinchDist = d;
    } else {
      view.x += cur.x - prev.x;
      view.y += cur.y - prev.y;
      schedule();
    }
  });
  const endPointer = (ev) => {
    pointers.delete(ev.pointerId);
    pinchDist = 0;
    if (!pointers.size) stage.classList.remove("grabbing");
  };
  stage.addEventListener("pointerup", endPointer);
  stage.addEventListener("pointercancel", endPointer);
  stage.addEventListener("dblclick", (ev) => {
    const r = stage.getBoundingClientRect();
    if (view.scale > view.fit * 1.05) fit();
    else zoomAt((2.5 * view.fit) / view.scale, ev.clientX - r.left, ev.clientY - r.top);
  });

  document.getElementById("lbZoomIn").onclick = () => zoomAt(1.3, ...center());
  document.getElementById("lbZoomOut").onclick = () => zoomAt(1 / 1.3, ...center());
  document.getElementById("lbFit").onclick = fit;
  levelBtn.onclick = () => {
    const [cx, cy] = center();
    zoomAt(1 / view.scale, cx, cy); // actual size (100% of pixels)
  };
  document.getElementById("lbClose").onclick = close;
  box.addEventListener("click", (ev) => {
    if (ev.target === box) close();
  });
  window.addEventListener("resize", () => !box.classList.contains("hidden") && fit());
  document.addEventListener("keydown", (ev) => {
    if (box.classList.contains("hidden")) return;
    if (ev.key === "Escape") close();
    else if (ev.key === "+" || ev.key === "=") zoomAt(1.3, ...center());
    else if (ev.key === "-") zoomAt(1 / 1.3, ...center());
    else if (ev.key === "0") fit();
  });
})();

init();
