const $ = (id) => document.getElementById(id);
const HEADERS = { "X-App": "rag-chatbot" };
let history = [];
let documentCount = 0;
let controller = null;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(url, options = {}) {
  const reply = await fetch(url, { ...options, headers: { ...HEADERS, ...options.headers } });
  if (!reply.ok) {
    const body = await reply.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${reply.status})`);
  }
  return reply;
}

// ---- Library ----
async function loadDocuments() {
  const { documents } = await (await api("/api/documents")).json();
  documentCount = documents.length;
  $("documents").replaceChildren(...documents.map((doc) => {
    const remove = el("button", { type: "button", textContent: "Remove" });
    remove.setAttribute("aria-label", `Remove ${doc.name}`);
    remove.onclick = async () => {
      if (!confirm(`Remove "${doc.name}" from your library?`)) return;
      await api(`/api/documents?name=${encodeURIComponent(doc.name)}`, { method: "DELETE" });
      loadDocuments();
    };
    const passages = doc.chunks === 1 ? "1 passage" : `${doc.chunks} passages`;
    return el("li", {}, el("div", {}, doc.name, el("small", { textContent: passages })), remove);
  }));
  $("hint").textContent = documentCount
    ? "Answers cite the passages they come from. Click a number to read one."
    : "Add a file to your library to begin.";
}

async function upload(files) {
  for (const file of files) {
    const item = el("li", { textContent: `Reading ${file.name}…` });
    $("uploads").append(item);
    const body = new FormData();
    body.append("file", file);
    try {
      await api("/api/documents", { method: "POST", body });
      item.remove();
      await loadDocuments();
    } catch (error) {
      item.textContent = `${file.name}: ${error.message}`;
      item.className = "failed";
      item.title = "Click to dismiss";
      item.onclick = () => item.remove();
    }
  }
}

$("files").onchange = (e) => { upload([...e.target.files]); e.target.value = ""; };
for (const type of ["dragover", "dragleave", "drop"]) {
  $("drop").addEventListener(type, (e) => {
    e.preventDefault();
    $("drop").classList.toggle("over", type === "dragover");
    if (type === "drop") upload([...e.dataTransfer.files]);
  });
}
// A file dropped outside the box should not replace the page.
for (const type of ["dragover", "drop"]) window.addEventListener(type, (e) => e.preventDefault());

// ---- Source passage ----
function showSource(source, button) {
  document.querySelectorAll(".cite.on").forEach((b) => b.classList.remove("on"));
  button?.classList.add("on");
  $("evidence-title").textContent = source.source;
  $("evidence-where").textContent = `Page ${source.page}${source.ocr ? ", read by OCR" : ""}`;
  $("evidence-text").textContent = source.text;
  $("evidence").hidden = false;
}
$("close-evidence").onclick = () => { $("evidence").hidden = true; };

// ---- Answer formatting (builds text nodes only, never raw HTML) ----
function inline(text, sources) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[\d+(?:\s*,\s*\d+)*\])/).flatMap((part) => {
    if (/^\*\*.+\*\*$/.test(part)) return [el("strong", {}, ...inline(part.slice(2, -2), sources))];
    if (/^`.+`$/.test(part)) return [el("code", { textContent: part.slice(1, -1) })];
    if (/^\[[\d\s,]+\]$/.test(part)) {
      return part.match(/\d+/g).map((n) => {
        const source = sources[n - 1];
        if (!source) return `[${n}]`;
        const button = el("button", { type: "button", className: "cite", textContent: n });
        button.title = `${source.source}, page ${source.page}`;
        button.onclick = () => showSource(source, button);
        return button;
      });
    }
    return [part];
  });
}

function format(text, sources) {
  const blocks = [];
  let list = null;
  let code = null;
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) {
      if (code) code = null;
      else { code = el("code"); blocks.push(el("pre", {}, code)); list = null; }
      continue;
    }
    if (code) { code.append(line + "\n"); continue; }
    const item = line.match(/^\s*(?:([-*•])|(\d+)[.)])\s+(.*)/);
    if (item) {
      const tag = item[1] ? "UL" : "OL";
      if (list?.tagName !== tag) {
        list = el(tag.toLowerCase(), item[2] ? { start: Number(item[2]) } : {});
        blocks.push(list);
      }
      list.append(el("li", {}, ...inline(item[3], sources)));
      continue;
    }
    list = null;
    if (line.trim()) {
      const heading = line.match(/^#{1,6}\s+(.*)/);
      blocks.push(heading
        ? el("p", {}, el("strong", {}, ...inline(heading[1], sources)))
        : el("p", {}, ...inline(line, sources)));
    }
  }
  return blocks;
}

// ---- Chat ----
async function ask(question) {
  $("empty").hidden = true;
  const answer = el("div", { className: "answer" });
  const chips = el("div", { className: "sources" });
  const note = el("p", { className: "note", textContent: "Searching your documents…" });
  const heading = el("h2", { className: "question", textContent: question });
  $("thread").append(heading, el("div", {}, answer, note, chips));
  heading.scrollIntoView();

  controller = new AbortController();
  $("send").textContent = "Stop";
  let text = "";
  let sources = [];
  let finished = false;

  const handle = (event) => {
    const thread = $("thread");
    const atBottom = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 60;
    if (event.type === "sources") {
      sources = event.sources;
      note.textContent = "Writing the answer…";
      chips.replaceChildren(...sources.map((s, i) => {
        const chip = el("button", { type: "button", textContent: `${i + 1}. ${s.source}, p. ${s.page}` });
        chip.onclick = () => showSource(s);
        return chip;
      }));
    } else if (event.type === "token") {
      text += event.text;
      note.hidden = true;
      answer.replaceChildren(...format(text, sources));
    } else if (event.type === "error") {
      throw new Error(event.message);
    } else if (event.type === "done") {
      finished = true;
      note.hidden = true;
    }
    if (atBottom) thread.scrollTop = thread.scrollHeight;
  };

  try {
    const reply = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: history.slice(-6), keyword_weight: Number($("weight").value) }),
      signal: controller.signal,
    });
    const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (buffer + value).split("\n");
      buffer = lines.pop();
      lines.filter(Boolean).forEach((line) => handle(JSON.parse(line)));
    }
    if (!finished) throw new Error("The answer was cut off. Ask again.");
    history.push({ role: "user", content: question }, { role: "assistant", content: text });
  } catch (error) {
    note.hidden = false;
    note.textContent = error.name === "AbortError" ? "Stopped." : error.message;
    note.className = error.name === "AbortError" ? "note" : "note failed";
  } finally {
    controller = null;
    $("send").textContent = "Ask";
  }
}

$("ask").onsubmit = (e) => {
  e.preventDefault();
  if (controller) return controller.abort();
  const question = $("question").value.trim();
  if (!question) return;
  $("question").value = "";
  $("question").style.height = "auto";
  ask(question);
};
$("question").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (!controller) $("ask").requestSubmit();
  }
};
$("question").oninput = (e) => {
  e.target.style.height = "auto";
  e.target.style.height = `${e.target.scrollHeight}px`;
};
$("new-chat").onclick = () => {
  controller?.abort();
  history = [];
  $("thread").replaceChildren($("empty"));
  $("empty").hidden = false;
  $("evidence").hidden = true;
};
$("open-library").onclick = (e) => { e.stopPropagation(); $("library").classList.toggle("open"); };
document.querySelector("main").onclick = () => $("library").classList.remove("open");

async function checkStatus() {
  try {
    const status = await (await api("/api/status")).json();
    $("status").className = status.ready ? "ready" : "";
    $("status").lastElementChild.textContent = status.message;
    $("model").textContent = `Running locally with ${status.model}`;
  } catch {
    $("status").className = "";
    $("status").lastElementChild.textContent = "The app server has stopped";
  }
}

checkStatus();
setInterval(checkStatus, 10000);
loadDocuments();
