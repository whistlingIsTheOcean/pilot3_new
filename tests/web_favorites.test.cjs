const { strict: assert } = require("node:assert");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const { createContext, runInContext } = require("node:vm");

function browserHarness() {
  const node = () => ({
    dataset: {}, attributes: {},
    addEventListener(name, handler) { this[name] = handler; },
    setAttribute(name, value) { this.attributes[name] = value; },
    querySelector() { return node(); },
  });
  const nodes = new Map();
  const stars = [];
  const storage = new Map();
  const requests = [];
  const context = createContext({
    document: {
      createElement: node,
      querySelector(selector) {
        if (!nodes.has(selector)) nodes.set(selector, node());
        return nodes.get(selector);
      },
      querySelectorAll: () => stars,
    },
    localStorage: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value) },
    crypto: require("node:crypto"),
    fetch: (url, request) => new Promise(resolve => requests.push({ url, resolve, payload: JSON.parse(request.body) })),
  });
  runInContext(readFileSync("pilot_search/web/research.js", "utf8"), context);
  return { context, nodes, requests, stars, storage };
}

test("a favorite click updates the star before saving and a failed removal restores it", async () => {
  const { context, nodes, requests, stars, storage } = browserHarness();
  const star = () => runInContext('favoriteButton({id:"paper"}, {run_id:"snapshot"})', context);
  stars.push(star());
  const add = stars[0].click();
  assert.equal(stars[0].textContent, "★");
  assert.equal(stars[0].disabled, true);
  stars.push(star());
  assert.equal(stars[1].textContent, "★");
  await stars[1].click();
  assert.equal(requests.length, 1);
  assert.equal(requests[0].payload.run_id, "snapshot");
  requests[0].resolve({ ok: true, json: async () => ({ favorite: true }) });
  await add;
  assert.equal(storage.get("acemap-research-favorites"), '["paper"]');
  assert.equal(stars[1].disabled, false);

  const remove = stars[1].click();
  assert.equal(stars[0].textContent, "☆");
  assert.equal(requests[1].payload.enabled, false);
  requests[1].resolve({ ok: false, json: async () => ({ error: "offline" }) });
  await remove;
  assert.equal(stars[0].textContent, "★");
  assert.equal(stars[0].disabled, false);
  assert.equal(storage.get("acemap-research-favorites"), '["paper"]');
  assert.match(nodes.get("#status").textContent, /保存失败/);
});

test("changing the primary limit requests a new view of the current run and keeps the last successful setting", async () => {
  const { context, nodes, requests, storage } = browserHarness();
  runInContext('currentRun = {run_id:"original", primary_limit:10}; renderRun = run => { currentRun = run; }', context);
  const select = nodes.get("#primary-limit");
  assert.equal(select.value, "10");
  select.value = "40";
  const update = select.change();
  assert.equal(requests[0].url, "/api/research/display_limit");
  assert.equal(requests[0].payload.primary_limit, 40);
  assert.equal(requests[0].payload.run_id, "original");
  requests[0].resolve({ ok: true, json: async () => ({ run: {run_id: "expanded", primary_limit: 40} }) });
  await update;
  assert.equal(storage.get("acemap-research-primary-limit"), "40");

  select.value = "20";
  const failed = select.change();
  assert.equal(requests[1].payload.run_id, "expanded");
  requests[1].resolve({ ok: false, json: async () => ({ error: "offline" }) });
  await failed;
  assert.equal(select.value, "40");
  assert.equal(storage.get("acemap-research-primary-limit"), "40");
});
