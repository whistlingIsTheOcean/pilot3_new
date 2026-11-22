const form = document.querySelector("#search-form");
const queryInput = document.querySelector("#query");
const submitButton = document.querySelector("#submit-button");
const statusLine = document.querySelector("#search-status");
const results = document.querySelector("#results");
const exampleButtons = document.querySelectorAll("[data-query]");
const details = document.querySelector("#query-details");
const authorForm = document.querySelector("#author-form");
let pendingRequest = null;

for (const button of exampleButtons) {
  button.addEventListener("click", () => {
    queryInput.value = button.dataset.query;
    form.requestSubmit();
  });
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const query = queryInput.value.trim();
  if (!query) {
    statusLine.textContent = "请输入搜索内容。";
    queryInput.focus();
    return;
  }
  submitSearch({
    query,
    slots: document.querySelector("#slots").value,
    router: document.querySelector("#router").value,
    author_choices: {},
  });
});

authorForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!pendingRequest) return;
  const choices = Object.fromEntries(new FormData(authorForm));
  submitSearch({
    ...pendingRequest,
    author_choices: { ...pendingRequest.author_choices, ...choices },
  });
});

async function submitSearch(payload) {
  if (submitButton.disabled) return;
  submitButton.disabled = true;
  for (const button of exampleButtons) button.disabled = true;
  results.hidden = true;
  details.hidden = true;
  statusLine.textContent = "正在检索论文和相关工作…";

  try {
    const response = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    renderDetails(data, payload);
    if (!data.plan.author_selections.length) {
      renderResults(data);
      results.hidden = false;
    }
    details.hidden = false;
    statusLine.textContent = "";
  } catch (error) {
    statusLine.textContent = error instanceof TypeError
      ? "无法连接检索服务，请确认本地服务已启动。"
      : (error.message || "搜索失败，请重试。");
  } finally {
    submitButton.disabled = false;
    for (const button of exampleButtons) button.disabled = false;
  }
}

function link(label, target) {
  try {
    const url = new URL(target);
    if (url.protocol === "https:" || url.protocol === "http:") {
      const anchor = document.createElement("a");
      anchor.href = url.href;
      anchor.textContent = label;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      return anchor;
    }
  } catch {
    // A paper can have no usable public URL.
  }
  return document.createTextNode(label);
}

function paperCard(paper, paths = []) {
  const item = document.createElement("li");
  const heading = document.createElement("h3");
  heading.append(link(paper.title, paper.url));
  item.append(heading);

  const authors = paths.length ? "" : paper.authors.join(", ");
  const details = [paper.publication_date, authors].filter(Boolean);
  if (details.length) {
    const metadata = document.createElement("p");
    metadata.className = "paper-details";
    metadata.textContent = details.join(" · ");
    item.append(metadata);
  }

  if (paths.length) {
    const evidence = document.createElement("ul");
    evidence.className = "evidence";
    const seen = new Set();
    for (const path of paths) {
      const key = JSON.stringify([path.anchor_graph_id, path.author_id]);
      if (seen.has(key)) continue;
      seen.add(key);
      const row = document.createElement("li");
      row.append(
        "与《", link(path.anchor_title, path.anchor_graph_id), "》共享作者 ",
        link(path.author_name, path.author_id), " · ",
        link("图谱记录", path.candidate_graph_id),
      );
      evidence.append(row);
    }
    item.append(evidence);
  }
  return item;
}

function setMessage(id, message) {
  const element = document.querySelector(id);
  element.textContent = message;
  element.hidden = !message;
}

function renderDetails(data, payload) {
  const { analysis, plan, notices } = data;
  const slotNames = { rules: "规则", spacy: "规则＋spaCy" };
  const routerNames = { rules: "规则", bart: "BART" };
  document.querySelector("#analysis-summary").textContent =
    "查询解析 · " + slotNames[analysis.slots] + " / " + routerNames[analysis.router]
    + " · " + analysis.elapsed_ms + " ms";
  document.querySelector("#parsed-intent").textContent = JSON.stringify({
    ...analysis.intent,
    ...(analysis.entities.length ? { entities: analysis.entities } : {}),
    ...(analysis.bart_intent ? { bart_intent: analysis.bart_intent, bart_scores: analysis.bart_scores } : {}),
    search_terms: plan.queries,
  }, null, 2);

  const noticeList = document.querySelector("#search-notices");
  noticeList.replaceChildren(...notices.map(message => {
    const paragraph = document.createElement("p");
    paragraph.textContent = message;
    return paragraph;
  }));

  const authorSection = document.querySelector("#author-section");
  const authorOptions = document.querySelector("#author-options");
  authorOptions.replaceChildren(...plan.author_selections.map(selection => {
    const group = document.createElement("fieldset");
    const legend = document.createElement("legend");
    legend.textContent = (selection.mention.role === "include" ? "包含 " : "排除 ")
      + selection.mention.name;
    group.append(legend);
    if (!selection.options.length) {
      group.append("请修改作者名字后重试。");
    }
    for (const option of selection.options) {
      const row = document.createElement("label");
      const choice = document.createElement("input");
      choice.type = "radio";
      choice.name = String(selection.index);
      choice.value = option.id;
      choice.required = true;
      row.append(choice, option.name + " · ");
      row.append(link(option.work_title || "暂无可展示作品", option.work_url));
      group.append(row);
    }
    return group;
  }));
  authorSection.hidden = !plan.author_selections.length;
  authorForm.querySelector("button").hidden = !plan.author_selections.length
    || plan.author_selections.some(selection => !selection.options.length);
  pendingRequest = plan.author_selections.length ? payload : null;

  document.querySelector("#method-section").hidden = !plan.method_paths.length;
  document.querySelector("#method-paths").replaceChildren(...plan.method_paths.map(path => {
    const row = document.createElement("li");
    const labels = path.relation === "solvesTask"
      ? [path.method, path.task]
      : [path.task, path.method];
    row.append(
      labels.join(" → ") + " · " + path.relation + " · ",
      link("来源论文", path.paper_url),
    );
    return row;
  }));
}

function renderResults(data) {
  const baseline = data.acemap_results;
  const related = data.multi_hop_results;
  document.querySelector("#baseline-list").replaceChildren(...baseline.map(paper => paperCard(paper)));
  document.querySelector("#graph-list").replaceChildren(
    ...related.map(candidate => paperCard(candidate.paper, candidate.evidence)),
  );
  document.querySelector("#baseline-count").textContent = baseline.length + " 篇";
  document.querySelector("#graph-count").textContent = related.length + " 篇";
  setMessage("#baseline-message", baseline.length ? "" : "Acemap 没有返回论文。");

  const messages = {
    unavailable: "多跳搜索暂不可用。",
    partial: "部分图谱查询暂不可用，已显示成功返回的结果。",
    no_anchors: "首轮结果中没有可链接到图谱的论文。",
    ok: related.length ? "" : "未找到符合条件的相关论文。",
  };
  setMessage("#graph-message", messages[data.enhancement_status]);
}
