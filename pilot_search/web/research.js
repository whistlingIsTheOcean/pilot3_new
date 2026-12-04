const searchForm = document.querySelector("#search-form");
const chatForm = document.querySelector("#chat-form");
const personalized = document.querySelector("#personalized");
const thinking = document.querySelector("#thinking");
const primaryLimit = document.querySelector("#primary-limit");
const primaryLimitKey = "acemap-research-primary-limit";
const savedPrimaryLimit = localStorage.getItem(primaryLimitKey);
primaryLimit.value = ["10", "20", "30", "40"].includes(savedPrimaryLimit) ? savedPrimaryLimit : "10";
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
let reading = {};
let picks = [];
let network = null;
let focusNode = null;
const readingPanel = document.querySelector("#reading-panel");
const readingNote = document.querySelector("#reading-note");
const selectionForm = document.querySelector("#selection-form");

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
      personalized: personalized.checked, thinking: thinking.checked, primary_limit: Number(primaryLimit.value), ...options,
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

function conceptEvidence(rows) {
  const details = element("details", null, "concept-evidence");
  details.append(element("summary", "查看概念原句（" + rows.length + "）"));
  if (!rows.length) details.append(element("p", "当前词表未在标题或可用摘要中匹配到概念。", "meta"));
  for (const row of rows) {
    const labels = [...new Set(row.mentions.map(hit => hit.label))];
    details.append(element("p", (row.field === "title" ? "标题" : "摘要") + " · " + labels.join("、"), "meta"));
    const quote = element("blockquote");
    const chars = Array.from(row.text);
    let end = 0;
    for (const hit of row.mentions) {
      const first = Math.max(end, hit.start - row.start);
      const last = hit.end - row.start;
      if (last <= first) continue;
      quote.append(chars.slice(end, first).join(""), element("mark", chars.slice(first, last).join("")));
      end = last;
    }
    quote.append(chars.slice(end).join(""));
    details.append(quote);
  }
  return details;
}

function readButton(paper) {
  const enabled = reading[paper.id]?.read === true;
  const button = element("button", enabled ? "已读" : "标记已读", "secondary");
  button.type = "button";
  button.setAttribute("aria-pressed", enabled);
  button.setAttribute("aria-label", (enabled ? "取消已读 " : "标记已读 ") + paper.title);
  button.dataset.readButton = "";
  button.addEventListener("click", () => execute("mark_read", {paper_id: paper.id, enabled: !enabled}));
  return button;
}

function resetPicks() {
  picks = [];
  document.querySelector("#reading-picks").replaceChildren();
  selectionForm.hidden = true;
  readingNote.textContent = "";
}

function showPicks(items, count) {
  picks = items;
  const papers = new Map([...currentRun.acemap_results, ...currentRun.multi_hop_results].map(p => [p.id, p]));
  const list = document.querySelector("#reading-picks");
  list.replaceChildren();
  for (const pick of items) {
    const paper = papers.get(pick.id);
    const item = renderPaper(paper, currentRun);
    const reason = pick.new_topics.length
      ? "新增覆盖 · " + pick.new_topics.join("、")
      : "按本轮相关性入选，已读与本组前序论文已涉及这些维度。";
    item.append(element("p", reason, "meta"));
    item.append(element("p", "归一化边际增益 " + pick.gain.toFixed(3) + "，其中社群贡献 " + pick.community_gain.toFixed(3), "meta"));
    list.append(item);
  }
  drawNetwork();
  readingNote.textContent = items.length
    ? (items.length < count ? "符合条件的未读论文共 " : "已选 ") + items.length + " 篇。"
    : "本轮没有符合当前条件的未读论文。";
  selectionForm.hidden = !items.length;
}

function renderLists(run) {
  document.querySelector("#primary").replaceChildren(...run.acemap_results.map(p => renderPaper(p, run)));
  document.querySelector("#related").replaceChildren(...run.multi_hop_results.map(p => renderPaper(p, run)));
  readingPanel.hidden = !run.acemap_results.length && !run.multi_hop_results.length;
}

function renderPaper(paper, run) {
  const item = element("li");
  const row = element("div", null, "paper");
  const actions = element("div", null, "reading-actions");
  actions.append(readButton(paper), favoriteButton(paper, run));
  row.append(linkedText(paper.url, paper.title), actions);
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
  item.append(conceptEvidence(reading[paper.id]?.sentences || []));
  return item;
}

function renderRun(run) {
  currentRun = run;
  resetPicks();
  configureNetwork();
  renderLists(run);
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
    run.plan.required_method ? "核对方法 " + run.plan.required_method : null,
    run.plan.subject_term ? "核对任务词根 " + run.plan.subject_term : null,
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

function addMessage(text, role, citations = [], toolTrace = []) {
  const message = element("div", text, "message " + role);
  if (toolTrace.length) {
    const tools = element("details");
    tools.append(element("summary", "查看正文检索过程（" + toolTrace.length + " 次工具操作）"));
    for (const call of toolTrace) tools.append(element("p",
      [call.tool, call.query, call.retrieval, call.source].filter(Boolean).join(" · ")));
    message.append(tools);
  }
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
  const controls = [searchForm.querySelector("button"), chatForm.querySelector("button"), newChat, personalized, thinking, primaryLimit,
    document.querySelector("#pick-one"), document.querySelector("#pick-four"), selectionForm.querySelector("button"),
    ...document.querySelectorAll("[data-read-button]")];
  for (const control of controls) control.disabled = true;
  status.textContent = action === "display_limit" ? "正在更新显示数量…" :
    action === "answer_selection" || action === "chat" ? "正在处理问题…" : "正在检索并核对证据…";
  try {
    const result = await request(action, options);
    if (result.favorite_change) {
      const {favorite_key: key, favorite: enabled} = result.favorite_change;
      if (enabled) favorites.add(key);
      else favorites.delete(key);
      localStorage.setItem("acemap-research-favorites", JSON.stringify([...favorites]));
      refreshFavorites(key);
    }
    if (result.reading) reading = result.reading;
    if (result.network) network = result.network;
    if (result.run) renderRun(result.run);
    else if (action === "mark_read") {
      resetPicks();
      renderLists(currentRun);
      drawNetwork();
      readingNote.textContent = options.enabled ? "已标记为已读，可以重新选文。" : "已取消已读标记。";
      status.textContent = "";
    } else if (action === "recommend") {
      showPicks(result.picks, options.count);
      status.textContent = "";
    }
    else status.textContent = "";
    if (result.reply && action === "chat") addMessage(result.reply, "assistant");
    if (result.reply && action === "search" && !result.run) status.textContent = result.reply;
    if (result.answer) addMessage(result.answer.text, "assistant", result.answer.citations, result.answer.tool_trace || []);
    return true;
  } catch (error) {
    status.textContent = error.message;
    if (action === "chat") addMessage(error.message, "assistant");
    return false;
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

primaryLimit.addEventListener("change", async () => {
  if (currentRun && !await execute("display_limit", {})) {
    primaryLimit.value = String(currentRun.primary_limit);
    return;
  }
  localStorage.setItem(primaryLimitKey, primaryLimit.value);
});

newChat.addEventListener("click", () => {
  resetPicks();
  reading = {};
  network = null;
  configureNetwork();
  readingPanel.hidden = true;
  document.querySelector("#selection-query").value = "";
  sessionId = newId();
  currentRun = null;
  for (const id of ["#primary", "#related", "#messages", "#author-choices"]) document.querySelector(id).replaceChildren();
  document.querySelector("#plan").hidden = true;
  document.querySelector("#method-evidence").hidden = true;
  status.textContent = "";
  document.querySelector("#message").focus();
});


for (const [id, count] of [["#pick-one", 1], ["#pick-four", 4]]) {
  document.querySelector(id).addEventListener("click", () => execute("recommend", {count}));
}

selectionForm.addEventListener("submit", event => {
  event.preventDefault();
  const query = document.querySelector("#selection-query").value.trim();
  if (!query || !picks.length || pending) return;
  addMessage(query + "（限定本次入选的 " + picks.length + " 篇）", "user");
  execute("answer_selection", {query, paper_ids: picks.map(p => p.id)});
});


document.querySelector("#community-example").addEventListener("click", () => {
  if (pending) return;
  document.querySelector("#query").value = "knowledge graph recommendation";
  execute("search", {query: "knowledge graph recommendation"});
});

const groupSelect = document.querySelector("#network-group");
const kindSelect = document.querySelector("#network-kind");
const plot = document.querySelector("#network-plot");

function configureNetwork() {
  focusNode = null;
  document.querySelector("#network-panel").hidden = !network?.nodes.length;
  if (!network?.nodes.length) return;
  function options(select, rows) {
    select.replaceChildren();
    for (const [value, label] of [["", "全部"], ...rows]) {
      const opt = element("option", label);
      opt.value = value;
      select.append(opt);
    }
  }
  options(groupSelect, network.clusters.map(c => [String(c.id), "社群 " + (c.id+1) + " · " + c.keywords.join(" / ")]));
  const kinds = new Set(network.edges.flatMap(e => e.kinds));
  options(kindSelect, [...kinds].map(kind => [kind, kind]));
  drawNetwork();
}

function svgNode(tag, attrs, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text) node.textContent = text;
  return node;
}

function groupColor(id) { return "hsl(" + ((id * 137.508 + 154) % 360) + " 50% 36%)"; }

function drawNetwork() {
  if (!network?.nodes.length) return;
  const {nodes, edges, clusters} = network;
  const groups = clusters.filter(c => !groupSelect.value || String(c.id) === groupSelect.value);
  const scope = new Set(groups.map(c => c.id));
  const filtered = edges.filter(e => scope.has(nodes[e.a].group) && scope.has(nodes[e.b].group)
    && (!kindSelect.value || e.kinds.includes(kindSelect.value)));
  const coords = new Map();
  // Layout from Xunyin Mining.html: separate golden-angle clusters, then a radial ego graph.
  if (focusNode === null) {
    const cols = Math.min(groups.length, Math.ceil(Math.sqrt(2*groups.length)));
    const rows = Math.ceil(groups.length/cols);
    groups.forEach((c,k) => {
      const members = nodes.map((v,i) => i).filter(i => nodes[i].group === c.id)
        .sort((a,b) => nodes[b].strength - nodes[a].strength);
      const cw=640/cols, ch=275/rows, count=Math.min(cols,groups.length-Math.floor(k/cols)*cols);
      const x=(k%cols+.5+(cols-count)/2)*cw, y=(Math.floor(k/cols)+.48)*ch;
      members.forEach((i,pos) => {
        const r=Math.sqrt(pos/Math.max(1,members.length-1)), a=pos*2.39996;
        coords.set(i,[x+cw*.39*r*Math.cos(a),y+ch*.34*r*Math.sin(a)]);
      });
    });
  } else {
    coords.set(focusNode,[320,137]);
    const nearby = filtered.filter(e => e.a===focusNode || e.b===focusNode)
      .map(e => e.a===focusNode ? e.b : e.a);
    nearby.forEach((i,k) => {
      const inner=k<6, outer=nearby.length>6, n=inner?Math.min(6,nearby.length):nearby.length-6;
      const a=((inner?k:k-6)+.33)*2*Math.PI/n;
      coords.set(i,[320+(inner&&outer?126:247)*Math.cos(a),137+(inner&&outer?52:105)*Math.sin(a)]);
    });
  }
  plot.replaceChildren();
  const visible = filtered.filter(e => coords.has(e.a) && coords.has(e.b));
  for (const edge of visible) {
    const [x1,y1]=coords.get(edge.a), [x2,y2]=coords.get(edge.b);
    const line=svgNode("line",{x1,y1,x2,y2,stroke:nodes[edge.a].group===nodes[edge.b].group?"#9db7ab":"#d1dbd7"});
    line.append(svgNode("title",{},edge.kinds.join("、")));
    plot.append(line);
  }
  const selected = new Set(picks.map(p => p.id));
  for (const [i,[x,y]] of coords) {
    const p=nodes[i], label=p.title+" · 社群 "+(p.group+1)+(p.read?" · 已读":"")+(selected.has(p.id)?" · 本次入选":"");
    const node=svgNode("g",{transform:"translate("+x+" "+y+")",role:"button",tabindex:"0","aria-label":label});
    node.append(svgNode("title",{},label),svgNode("circle",{r:14,fill:"transparent"}));
    if (selected.has(p.id)) node.append(svgNode("circle",{r:11,fill:"white",stroke:"#142f29","stroke-width":2}));
    node.append(svgNode("circle",{r:focusNode===i?9:7,fill:groupColor(p.group)}));
    if (p.read) node.append(svgNode("text",{y:4,"text-anchor":"middle",fill:"white","font-size":11},"✓"));
    const select=()=>{ focusNode=i; drawNetwork(); document.querySelector("#network-all").focus(); };
    node.addEventListener("click",select);
    node.addEventListener("keydown",e=>{if (e.key==="Enter"||e.key===" ") { e.preventDefault(); select(); }});
    plot.append(node);
  }
  document.querySelector("#network-all").disabled=focusNode===null;
  document.querySelector("#network-stats").textContent=coords.size+" 篇论文 · "+visible.length+" 对关系 · "+new Set([...coords.keys()].map(i => nodes[i].group)).size+" 个社群";
  const focus=document.querySelector("#network-focus");
  focus.replaceChildren();
  if (focusNode!==null) {
    const p=nodes[focusNode], paper=[...currentRun.acemap_results,...currentRun.multi_hop_results].find(item=>item.id===p.id);
    focus.append(linkedText(paper?.url,p.title), " · 社群 "+(p.group+1)+" · "+(coords.size-1)+" 篇邻居 ");
    if (paper) focus.append(readButton(paper));
  }
  const coverage=document.querySelector("#network-coverage");
  const table=element("table"), header=element("tr");
  for (const text of ["社群与关键词","已读覆盖","加入本次推荐后"]) header.append(element("th",text));
  table.append(header);
  for (const c of groups) {
    let remaining=1-c.before;
    for (const p of nodes) if (selected.has(p.id)) remaining*=1-Math.min(1,p.mass[c.id]||0);
    const row=element("tr"), key=element("td");
    const swatch=element("i");swatch.style.backgroundColor=groupColor(c.id);
    key.append(swatch,"社群 "+(c.id+1)+" · "+(c.keywords.join(" / ")||"单篇论文"));
    row.append(key);
    for (const value of [c.before,1-remaining]) {
      const cell=element("td"), meter=element("meter");
      meter.min=0;meter.max=1;meter.value=value;meter.setAttribute("aria-label","社群覆盖");
      cell.append(meter," "+Math.round(value*100)+"%");row.append(cell);
    }
    table.append(row);
  }
  coverage.replaceChildren(table);
}

groupSelect.addEventListener("change",()=>{focusNode=null; drawNetwork();});
kindSelect.addEventListener("change",drawNetwork);
document.querySelector("#network-all").addEventListener("click",()=>{focusNode=null; drawNetwork();});
