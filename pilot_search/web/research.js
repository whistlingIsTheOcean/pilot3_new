const searchForm = document.querySelector("#search-form");
const chatForm = document.querySelector("#chat-form");
const personalized = document.querySelector("#personalized");
const thinking = document.querySelector("#thinking");
thinking.checked = localStorage.getItem("acemap-research-thinking") === "true";
thinking.addEventListener("change", () => localStorage.setItem("acemap-research-thinking", thinking.checked));
const status = document.querySelector("#status");
const messages = document.querySelector("#messages");
const authorChoices = document.querySelector("#author-choices");
const newChat = document.querySelector("#new-chat");
const userId = localStorage.getItem("acemap-research-user") || newId();
localStorage.setItem("acemap-research-user", userId);
const favorites = new Set(JSON.parse(localStorage.getItem("acemap-research-favorites") || "[]"));
const savingFavorites = new Map();
let sessionId = newId();
let currentRun = null;
let pending = false;

function newId() {
  return crypto.randomUUID().replaceAll("-", "");
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function linkedText(url, label) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      const link = element("a", label);
      link.href = parsed.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      return link;
    }
  } catch {
    // Some records have no link.
  }
  return element("strong", label);
}

async function request(action, options) {
  const response = await fetch("/api/research/" + action, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({
      user_id: userId, session_id: sessionId, run_id: currentRun?.run_id,
      personalized: personalized.checked, thinking: thinking.checked, ...options,
    }),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "请求失败");
  return result;
}

function showFavorite(button) {
  const key = button.dataset.favoriteKey;
  const saving = savingFavorites.has(key);
  const enabled = savingFavorites.get(key) ?? favorites.has(key);
  button.textContent = enabled ? "★" : "☆";
  button.setAttribute("aria-pressed", enabled);
  button.setAttribute("aria-busy", saving);
  button.title = saving ? "正在保存收藏状态" : (enabled ? "取消收藏" : "收藏");
  button.disabled = saving;
}

function refreshFavorites(key) {
  for (const button of document.querySelectorAll("button[data-favorite-key]")) {
    if (button.dataset.favoriteKey === key) showFavorite(button);
  }
}

function favoriteButton(paper, run) {
  const favorite = element("button", null, "secondary");
  const favoriteKey = paper.doi ? "doi:" + paper.doi.toLowerCase() : paper.id;
  favorite.dataset.favoriteKey = favoriteKey;
  showFavorite(favorite);
  favorite.type = "button";
  favorite.setAttribute("aria-label", "收藏或取消收藏");
  favorite.addEventListener("click", async () => {
    if (savingFavorites.has(favoriteKey)) return;
    const enabled = !favorites.has(favoriteKey);
    savingFavorites.set(favoriteKey, enabled);
    refreshFavorites(favoriteKey);
    try {
      await request("favorite", {run_id: run.run_id, paper_id: paper.id, enabled, event_id: newId()});
      if (enabled) favorites.add(favoriteKey);
      else favorites.delete(favoriteKey);
      try {
        localStorage.setItem("acemap-research-favorites", JSON.stringify([...favorites]));
      } catch {
        status.textContent = "收藏状态已保存，浏览器未能缓存星标。";
      }
    } catch (error) {
      status.textContent = `收藏状态保存失败。${error.message}`;
    } finally {
      savingFavorites.delete(favoriteKey);
      refreshFavorites(favoriteKey);
    }
  });
  return favorite;
}

function renderPaper(paper, run) {
  const item = element("li");
  const row = element("div", null, "paper");
  row.append(linkedText(paper.url, paper.title), favoriteButton(paper, run));
  item.append(row);
  const metadata = [paper.publication_date, paper.authors.slice(0, 4).join("、")].filter(Boolean);
  if (run.pool.channels.arxiv?.includes(paper.id)) metadata.push("arXiv 预印本");
  if (run.ranking.some((entry) => entry.candidate_id === paper.id && entry.interest_boost > 0)) {
    metadata.push("兴趣 PPR 提升");
  }
  if (metadata.length) item.append(element("p", metadata.join(" · "), "meta"));
  const labels = {shared_author_topic: "同作者且同主题", shared_author: "共享作者", shared_topic: "共享主题",
    references: "锚点论文的参考文献", cited_by: "引用锚点论文", mentions_work: "标题或摘要提及锚点 · 引用未核实"};
  for (const path of run.pool.paths.filter((path) => path.candidate_id === paper.id).slice(0, 3)) {
    const author = path.relation.startsWith("shared_author") ? path.label || path.via : path.label;
    const evidence = element("p", [path.evidence_id, path.source, labels[path.relation], author, path.topic_phrase || path.topic_id]
      .filter(Boolean).join(" · "), "meta");
    const anchor = run.pool.papers.find(paper => paper.id === path.anchor_id);
    evidence.append(" · ", linkedText(anchor?.url || path.anchor_id, "锚点论文"));
    item.append(evidence);
  }
  return item;
}

function renderRun(run) {
  currentRun = run;
  document.querySelector("#primary").replaceChildren(...run.acemap_results.map((paper) => renderPaper(paper, run)));
  document.querySelector("#related").replaceChildren(...run.multi_hop_results.map((paper) => renderPaper(paper, run)));
  const plan = document.querySelector("#plan");
  const activeRanks = new Set(run.ranking.flatMap(entry => Object.keys(entry.channel_ranks)));
  const methods = document.querySelector("#method-evidence");
  methods.hidden = !run.plan.method_paths.length;
  methods.querySelector("ul").replaceChildren(...run.plan.method_paths.map(path => {
    const item = element("li", [path.task, path.relation, path.method].join(" · ") + " · ");
    item.append(linkedText(path.paper_url, "来源论文"));
    return item;
  }));
  plan.hidden = false;
  plan.querySelector("p").textContent = [
    run.plan.queries.filter(Boolean).join(" / "),
    run.plan.topic_scope,
    run.plan.date_from || run.plan.date_to ? [run.plan.date_from || "不限", run.plan.date_to || "不限"].join(" 至 ") : null,
    "在线锚点查询 " + run.attempted_terms.filter(Boolean).join(" / "),
    run.ranking.length ? [
      run.recall_model ? `向量召回 ${run.recall_model}` : null,
      activeRanks.has("text_similarity") ? "BGE-small 文本相似度" : null,
      activeRanks.has("query_ppr") ? "图谱 PPR" : null,
      activeRanks.has("cross_encoder") ? "交叉编码器精排已执行" : "交叉编码器精排未执行",
    ].filter(Boolean).join(" / ") : null,
    ...run.interest_sources,
  ].filter(Boolean).join(" · ");
  status.textContent = run.notices.join(" ") ||
    (run.acemap_results.length || run.multi_hop_results.length ? "检索完成" : "没有可核验的匹配结果");
  renderAuthorChoices(run);
}

function renderAuthorChoices(run) {
  authorChoices.replaceChildren();
  if (!run.plan.author_selections.length) return;
  const form = element("form");
  for (const selection of run.plan.author_selections) {
    const field = element("fieldset");
    field.append(element("legend", selection.mention.name));
    for (const author of selection.options) {
      const label = element("label");
      const radio = element("input");
      radio.type = "radio";
      radio.name = String(selection.index);
      radio.value = author.id;
      radio.required = true;
      label.append(radio, " ", author.name + (author.work_title ? " · " + author.work_title : ""));
      field.append(label);
    }
    if (!selection.options.length) field.append(element("p", "没有可核验的作者，请改写查询。"));
    form.append(field);
  }
  if (run.plan.author_selections.every((selection) => selection.options.length)) {
    const button = element("button", "确认作者并搜索");
    button.type = "submit";
    form.append(button);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      execute("search", {query: run.query, author_choices: Object.fromEntries(new FormData(form))});
    });
  }
  authorChoices.append(form);
}

function addMessage(text, role, citations = []) {
  const message = element("div", text, "message " + role);
  for (const source of citations) {
    const details = element("details");
    const sourceLabel = source.kind === "full_text" ? "正文" : source.kind === "abstract" ? "摘要" : "标题";
    details.append(element("summary", [sourceLabel, source.section_title, source.evidence_id, source.paper_id]
      .filter(Boolean).join(" · ")));
    details.append(element("p", source.text || source.quote), linkedText(source.source_url, source.kind === "full_text" ? "查看正文" : "查看论文"));
    message.append(details);
  }
  messages.append(message);
  messages.scrollTop = messages.scrollHeight;
}

async function execute(action, options) {
  if (pending) return;
  pending = true;
  const controls = [searchForm.querySelector("button"), chatForm.querySelector("button"), newChat, personalized, thinking];
  for (const control of controls) control.disabled = true;
  status.textContent = action === "chat" ? "正在处理问题…" : "正在检索并核对证据…";
  try {
    const result = await request(action, options);
    if (result.run) renderRun(result.run);
    else status.textContent = "";
    if (result.reply && action === "chat") addMessage(result.reply, "assistant");
    if (result.reply && action === "search" && !result.run) status.textContent = result.reply;
    if (result.answer) addMessage(result.answer.text, "assistant", result.answer.citations);
  } catch (error) {
    status.textContent = error.message;
    if (action === "chat") addMessage(error.message, "assistant");
  } finally {
    pending = false;
    for (const control of controls) control.disabled = false;
  }
}

for (const [form, input, action] of [
  [searchForm, document.querySelector("#query"), "search"], [chatForm, document.querySelector("#message"), "chat"],
]) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const query = input.value.trim();
    if (!query || pending) return;
    if (action === "chat") {
      addMessage(query, "user");
      input.value = "";
    }
    execute(action, {query});
  });
}

personalized.addEventListener("change", () => {
  if (currentRun) execute("rerank", {});
});

newChat.addEventListener("click", () => {
  sessionId = newId();
  currentRun = null;
  for (const id of ["#primary", "#related", "#messages", "#author-choices"]) document.querySelector(id).replaceChildren();
  document.querySelector("#plan").hidden = true;
  document.querySelector("#method-evidence").hidden = true;
  status.textContent = "";
  document.querySelector("#message").focus();
});
