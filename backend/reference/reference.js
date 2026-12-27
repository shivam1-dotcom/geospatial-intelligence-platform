"use strict";
const $ = (id) => document.getElementById(id);
const node = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = String(text);
  if (cls) e.className = cls;
  return e;
};
const setText = (id, text) => ($(id).textContent = text);
const pretty = (v) => JSON.stringify(v, null, 2);
const base = "/api/v1/";
const mobile = window.matchMedia("(max-width:780px)");
const index = new Map();
const title = document.querySelector("h1");
const article = document.querySelector("article");
const form = $("request");
const send = form.querySelector("button");
const dialog = $("credentials");
let spec;
let current;
let filter = "ALL";
let token = "";
let controls = [];
let active;
let url;
let timer;
let openAccess = false;

function toggleBrowser(open) {
  $("operations").classList.toggle("open", open);
  $("browse").setAttribute("aria-expanded", String(open));
  setText("browse", open ? "Close operation list" : "Browse operations");
  if (open && mobile.matches) window.scrollTo(0, 0);
}
function navigation(scroll = false) {
  const q = $("search").value.trim().toLowerCase();
  let count = 0;
  const groups = new Map();
  const list = $("paths");
  list.replaceChildren();
  let selected;
  for (const op of index.values()) {
    if (filter !== "ALL" && filter !== op.method) continue;
    if (
      ![op.group, op.path, op.method, op.summary, op.role]
        .join(" ")
        .toLowerCase()
        .includes(q)
    )
      continue;
    if (!groups.has(op.group)) groups.set(op.group, []);
    groups.get(op.group).push(op);
  }
  for (const [group, ops] of [...groups].sort(([a], [b]) =>
    a.localeCompare(b),
  )) {
    list.append(node("h2", group));
    for (const op of ops) {
      const a = node("a");
      a.href = "#" + op.id;
      a.title = op.summary;
      a.append(
        node("span", op.method, "tag " + op.method.toLowerCase()),
        node("span", op.path.slice(base.length - 1)),
      );
      if (current === op) {
        a.setAttribute("aria-current", "page");
        selected = a;
      }
      a.onclick = () => {
        toggleBrowser(false);
        if (op === current) window.scrollTo(0, 0);
      };
      list.append(a);
      count++;
    }
  }
  if (!count)
    list.append(
      node("p", "No matches. Try a different path or clear the filters."),
    );
  setText("count", count + " / " + index.size);
  if (scroll && selected && list.offsetHeight > 0) {
    let heading = selected;
    while (heading.previousElementSibling && heading.nodeName !== "H2")
      heading = heading.previousElementSibling;
    const offset =
      selected.getBoundingClientRect().top -
      heading.getBoundingClientRect().top;
    list.scrollTop +=
      selected.getBoundingClientRect().top -
      list.getBoundingClientRect().top -
      (offset < list.clientHeight - 90
        ? offset + 18
        : list.clientHeight * 0.35);
  }
}

function error(text = "") {
  $("form-error").hidden = !text;
  setText("form-error", text);
}
function clear() {
  active?.abort();
  active = undefined;
  if (url) URL.revokeObjectURL(url);
  url = undefined;
  $("save").removeAttribute("href");
  $("preview").removeAttribute("src");
  for (const key of ["output", "preview", "save", "meta"]) $(key).hidden = true;
  $("blank").hidden = false;
  for (const key of ["output", "stats", "meta"]) setText(key, "");
  $("status").className = "";
  setText("status", "Ready");
  send.disabled = false;
  send.textContent = "Send request";
  error();
}
function describe(param) {
  const schema = param.schema;
  const simple = schema.anyOf?.find((a) => a.type !== "null") || schema;
  const options =
    simple.enum || (simple.type === "boolean" ? [true, false] : []);
  const wrapper = node("div");
  const head = node("div", undefined, "param-head");
  const label = node("label", param.name);
  label.htmlFor = "param-" + param.name;
  if (param.required) label.append(node("span", "required", "required"));
  const kind =
    simple.type === "array"
      ? (simple.items.type || "value") + "[]"
      : simple.type || "text";
  head.append(label, node("span", param.in + " · " + kind, "dim"));
  const field = node(options.length ? "select" : "input");
  field.id = label.htmlFor;
  field.name = param.name;
  field.required = !!param.required;
  if (options.length) {
    field.append(
      new Option(param.required ? "Select a value" : "Use default", ""),
    );
    for (const v of options) field.append(new Option(String(v), String(v)));
  } else if (["number", "integer"].includes(simple.type)) {
    field.type = "number";
    field.step = simple.type === "number" ? "any" : "1";
    if (simple.minimum !== undefined) field.min = String(simple.minimum);
    if (simple.maximum !== undefined) field.max = String(simple.maximum);
  } else if (simple.format === "date") field.type = "date";
  else {
    field.type = "text";
    if (simple.maxLength) field.maxLength = simple.maxLength;
    if (simple.minLength) field.minLength = simple.minLength;
  }
  const value = param.example ?? schema.default;
  field.value =
    value == null
      ? ""
      : Array.isArray(value)
        ? value.join(", ")
        : String(value);
  if (!param.required && !field.value) field.placeholder = "Optional";
  wrapper.append(head, field);
  const notes = [
    param.description,
    simple.type === "array" ? "Separate multiple values with commas." : null,
    param.name === "index" && current.path.startsWith(base + "forecast/")
      ? "Absolute time index. The first test issue is 14588 in the full study."
      : null,
    param.name === "key" && current.queue
      ? "Use a job ID from the jobs list."
      : null,
  ].filter(Boolean);
  if (notes.length) wrapper.append(node("p", notes.join(" "), "input-note"));
  $("params").append(wrapper);
  controls.push({ param, field, multiple: simple.type === "array" });
}

function showSchema(op) {
  const panel = $("schema");
  panel.replaceChildren();
  const seen = new Set();
  function add(name, body) {
    panel.append(node("h3", name), node("pre", pretty(body)));
    for (const match of JSON.stringify(body).matchAll(
      /"#\/components\/schemas\/([^"]+)"/g,
    )) {
      const key = match[1];
      if (seen.has(key) || !Object.hasOwn(spec.components.schemas, key))
        continue;
      seen.add(key);
      add(key, spec.components.schemas[key]);
    }
  }
  if (op.parameters?.length) add("Parameters", op.parameters);
  if (op.requestBody) add("Request body", op.requestBody);
  add("Responses", op.responses);
}

function requestDetails() {
  let path = current.path;
  const query = new URLSearchParams();
  for (const { param, field, multiple } of controls) {
    const raw = field.value.trim();
    if (!raw && param.required)
      throw new Error("Enter a value for " + param.name + ".");
    if (!raw) continue;
    if (param.in === "path") {
      if (raw === "." || raw === ".." || /[\\/]/.test(raw))
        throw new Error("Provide one path segment for " + param.name + ".");
      path = path.replace("{" + param.name + "}", encodeURIComponent(raw));
    } else if (param.in === "query") {
      for (const v of multiple ? raw.split(",") : [raw])
        if (v.trim()) query.append(param.name, v.trim());
    }
  }
  const endpoint = new URL(path, location.origin);
  if (
    endpoint.origin !== location.origin ||
    !endpoint.pathname.startsWith(base)
  )
    throw new Error("Choose a local API operation.");
  endpoint.search = query.toString();
  let body;
  if (current.payload) {
    try {
      body = JSON.stringify(JSON.parse($("body").value));
    } catch {
      throw new Error("Enter valid JSON. Check commas, quotes and brackets.");
    }
  }
  return { endpoint, body };
}

function command() {
  try {
    const { endpoint, body } = requestDetails();
    const quote = (s) => "'" + s.replaceAll("'", "'\\''") + "'";
    const parts = ["curl -sS -X " + current.method];
    if (current.role !== "public" && (!openAccess || token))
      parts.push('-H "Authorization: Bearer $GEOMIND_KEY"');
    if (body)
      parts.push(
        "-H 'Content-Type: application/json'",
        "--data-raw " + quote(body),
      );
    parts.push(quote(endpoint.href));
    setText("curl", parts.join(" "));
  } catch (e) {
    setText("curl", e.message);
  }
}

function select(reset = false) {
  const id = location.hash.slice(1);
  current =
    index.get(id) ||
    index.get("get/forecast/demand") ||
    index.values().next().value;
  clear();
  clearTimeout(timer);
  setText("copy", "Copy URL");
  setText("group", current.group);
  const role =
    current.role === "public"
      ? "Public"
      : current.role === "operator"
        ? "Operator"
        : "Viewer or operator";
  setText(
    "role",
    role + (openAccess && current.role !== "public" ? " · local access" : ""),
  );
  title.textContent = current.summary;
  document.title = current.summary + " · GeoMind API";
  setText("summary", current.op.description);
  setText("method", current.method);
  $("method").classList.toggle("post", current.method === "POST");
  setText("path", current.path);
  $("params").replaceChildren();
  controls = [];
  for (const param of current.op.parameters || []) describe(param);
  $("json").hidden = !current.payload;
  $("body").value = current.payload ? pretty(current.payload.example) : "";
  $("acknowledge").hidden = !current.writes;
  $("ack").checked = false;
  $("ack").required = current.writes;
  $("ack").disabled = !current.writes;
  setText(
    "example-note",
    current.writes
      ? "This request changes the job queue. Review the action before sending."
      : current.queue
        ? "Supply a job ID returned by this server."
        : controls.length || current.payload
          ? "Examples use the bundled NYC release. Change values for other studies."
          : "This operation takes no parameters.",
  );
  $("definition").open = false;
  showSchema(current.op);
  command();
  if (!reset) {
    navigation(true);
    toggleBrowser(false);
    window.scrollTo(0, 0);
  }
}

function display(result, bytes, elapsed) {
  const format = (result.headers.get("content-type") || "")
    .split(";")[0]
    .toLowerCase();
  const filename =
    {
      "image/png": "layer.png",
      "image/webp": "layer.webp",
      "text/csv": "geomind.csv",
      "text/html": "report.html",
    }[format] || "response.json";
  const image = ["image/png", "image/webp"].includes(format);
  const id = result.headers.get("x-request-id");
  url = URL.createObjectURL(
    new Blob([bytes], { type: image ? format : "application/octet-stream" }),
  );
  $("save").href = url;
  $("save").download = filename;
  $("save").hidden = false;
  $("blank").hidden = true;
  setText("status", result.status + " " + result.statusText);
  $("status").className = result.ok ? "success" : "error";
  setText(
    "stats",
    elapsed + " ms · " + bytes.byteLength.toLocaleString() + " B",
  );
  const tags = [format, id && "Request " + id].filter(Boolean);
  if (image) {
    $("preview").hidden = false;
    $("preview").src = url;
  } else {
    const limit = 90000;
    let text = new TextDecoder().decode(bytes.slice(0, limit));
    if (bytes.byteLength <= limit && format.includes("json")) {
      try {
        text = pretty(JSON.parse(text));
      } catch {}
    }
    if (bytes.byteLength > limit || text.length > limit) {
      text = text.slice(0, limit) + "\n…";
      tags.unshift("Preview shortened. Download the full response above.");
    }
    setText("output", text);
    $("output").hidden = false;
  }
  setText("meta", tags.join(" · "));
  $("meta").hidden = false;
}
async function execute(event) {
  event.preventDefault();
  if (!current || active) return;
  clear();
  let args;
  try {
    args = requestDetails();
  } catch (e) {
    error(e.message);
    return;
  }
  const headers = {};
  if (token && current.role !== "public")
    headers.Authorization = "Bearer " + token;
  if (args.body) headers["Content-Type"] = "application/json";
  const pending = new AbortController();
  active = pending;
  send.disabled = true;
  send.textContent = "Waiting…";
  setText("status", "Request sent");
  const start = performance.now();
  const deadline = setTimeout(() => pending.abort(), 120000);
  try {
    const response = await fetch(args.endpoint, {
      method: current.method,
      headers,
      body: args.body,
      signal: pending.signal,
      mode: "same-origin",
      redirect: "error",
      credentials: "omit",
      cache: "no-store",
    });
    const bytes = await response.arrayBuffer();
    if (active !== pending) return;
    display(response, bytes, Math.round(performance.now() - start));
    if (window.matchMedia("(max-width:1080px)").matches)
      document.querySelector(".output").scrollIntoView({ block: "start" });
  } catch (e) {
    if (active !== pending) return;
    error(
      e.name === "AbortError"
        ? "The request timed out. Check job status before resubmitting."
        : "The local server did not return a response. Check your connection and try again.",
    );
    setText("status", "Request failed");
  } finally {
    clearTimeout(deadline);
    if (active === pending) {
      active = undefined;
      send.disabled = false;
      send.textContent = "Send request";
    }
  }
}

function changeKey(next) {
  token = next;
  setText("access", next ? "Key set" : "Access key");
  $("key").value = "";
  dialog.close();
  if (current) {
    clear();
    command();
  }
}
function bind() {
  $("search").oninput = () => navigation();
  for (const button of document.querySelectorAll("[data-filter]")) {
    button.onclick = () => {
      filter = button.dataset.filter;
      for (const item of document.querySelectorAll("[data-filter]"))
        item.setAttribute("aria-pressed", String(item === button));
      navigation();
    };
  }
  $("browse").onclick = () =>
    toggleBrowser(!$("operations").classList.contains("open"));
  $("access").onclick = () => dialog.showModal();
  $("auth-form").onsubmit = (e) => {
    e.preventDefault();
    changeKey($("key").value.trim());
  };
  dialog.onclose = () => {
    $("key").value = "";
  };
  $("forget").onclick = () => changeKey("");
  $("dismiss").onclick = () => dialog.close();
  form.onsubmit = execute;
  form.oninput = () => {
    error();
    command();
  };
  $("copy").onclick = async () => {
    try {
      const link = requestDetails().endpoint.href;
      if (!navigator.clipboard)
        throw new Error(
          "Copy is unavailable. Use the command line section below.",
        );
      await navigator.clipboard.writeText(link);
      setText("copy", "Copied");
      clearTimeout(timer);
      timer = setTimeout(() => setText("copy", "Copy URL"), 1500);
    } catch (e) {
      error(
        e.name === "NotAllowedError"
          ? "Clipboard access was denied. Use the command line section below."
          : e.message,
      );
    }
  };
  $("reset").onclick = () => select(true);
  window.addEventListener("hashchange", () => select());
  window.addEventListener("pagehide", () => {
    token = "";
    $("key").value = "";
    clear();
    setText("access", "Access key");
    command();
  });
}
async function boot() {
  try {
    const response = await fetch("/openapi.json", {
      mode: "same-origin",
      redirect: "error",
    });
    if (!response.ok) throw new Error("Missing API specification");
    spec = await response.json();
    openAccess = spec.security?.some(
      (entry) => Object.keys(entry).length === 0,
    );
    for (const [path, methods] of Object.entries(spec.paths)) {
      if (!path.startsWith(base)) continue;
      for (const [verb, op] of Object.entries(methods)) {
        if (!["get", "post"].includes(verb)) continue;
        const method = verb.toUpperCase();
        const id = verb + path.slice(base.length - 1);
        const queue = path.startsWith(base + "jobs");
        const payload = op.requestBody?.content?.["application/json"];
        index.set(id, {
          method,
          id,
          path,
          op,
          queue,
          payload,
          writes: queue && method === "POST",
          group: op.tags?.[0] || "Other",
          summary: op.summary,
          role: op["x-minimum-role"],
        });
      }
    }
    if (index.size === 0) throw new Error("Empty service");
    setText(
      "auth-copy",
      openAccess
        ? "This local demo allows requests without a key. Other installations may require one."
        : "Send your viewer or operator key only to this server. The health check is public.",
    );
    setText(
      "version",
      "GeoMind AI " + spec.info.version + " · " + index.size + " operations",
    );
    bind();
    article.hidden = false;
    select();
    $("loading").hidden = true;
  } catch {
    article.hidden = true;
    setText(
      "loading",
      "The API specification is unavailable. Check this server and reload the page.",
    );
  }
}
boot();
