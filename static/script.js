// Polyglot AI client: multi-chat threads, streaming SSE, safe DOM Markdown, TTS & upload Q&A

const chatBox = document.getElementById("chatBox");
const userInput = document.getElementById("userInput");
const sendBtn = document.getElementById("sendBtn");
const typingEl = document.getElementById("typing");
const typingLabel = document.getElementById("typingLabel");
const themeSelect = document.getElementById("themeSelect");
const bgSelect = document.getElementById("bgSelect");
const langSelect = document.getElementById("langSelect");
const voiceBtn = document.getElementById("voiceBtn");
const stopSpeakBtn = document.getElementById("stopSpeakBtn");
const headerStopSpeakBtn = document.getElementById("headerStopSpeakBtn");
const ttsToggle = document.getElementById("ttsToggle");
const fileInput = document.getElementById("fileInput");
const attachBtn = document.getElementById("attachBtn");
const downloadBtn = document.getElementById("downloadBtn");
const clearBtn = document.getElementById("clearBtn");

const newChatBtn = document.getElementById("newChatBtn");
const conversationList = document.getElementById("conversationList");
const docsSection = document.getElementById("docsSection");
const docList = document.getElementById("docList");
const docCountBadge = document.getElementById("docCountBadge");
const activeConvTitle = document.getElementById("activeConvTitle");

const sidebar = document.getElementById("sidebar");
const sidebarBackdrop = document.getElementById("sidebarBackdrop");
const sidebarToggleBtn = document.getElementById("sidebarToggleBtn");
const closeSidebarBtn = document.getElementById("closeSidebarBtn");

const openPasswordModalBtn = document.getElementById("openPasswordModalBtn");
const passwordModal = document.getElementById("passwordModal");
const closePasswordModalBtn = document.getElementById("closePasswordModalBtn");
const cancelPasswordModalBtn = document.getElementById("cancelPasswordModalBtn");
const changePasswordForm = document.getElementById("changePasswordForm");
const currentPasswordInput = document.getElementById("currentPasswordInput");
const newPasswordInput = document.getElementById("newPasswordInput");
const confirmPasswordInput = document.getElementById("confirmPasswordInput");
const passwordModalError = document.getElementById("passwordModalError");
const savePasswordBtn = document.getElementById("savePasswordBtn");

const toastContainer = document.getElementById("toastContainer");

const csrfToken =
  document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
const initialTheme = document.body.dataset.theme || "light";
const initialLang = document.body.dataset.lang || "auto";
const currentUsername = document.body.dataset.username || "user";

const SPEECH_LANG_MAP = {
  auto: "en-US",
  en: "en-US",
  hi: "hi-IN",
  fr: "fr-FR",
  de: "de-DE",
  ta: "ta-IN",
};

let selectedLang = initialLang;
let recognition = null;
let listening = false;
let conversations = [];
let activeConvId = null;
let chatMessages = [];
let isSending = false;

// ------------------- Utilities & Toasts -------------------
function makeSvgIcon(type) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("width", "13");
  svg.setAttribute("height", "13");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");

  const paths = {
    copy: [
      '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>',
      '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    ],
    speak: [
      '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/>',
      '<path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>',
    ],
    trash: [
      '<polyline points="3 6 5 6 21 6"/>',
      '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>',
    ],
    edit: [
      '<path d="M12 20h9"/>',
      '<path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/>',
    ],
    doc: [
      '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>',
      '<polyline points="14 2 14 8 20 8"/>',
    ],
  };

  svg.innerHTML = (paths[type] || []).join("");
  return svg;
}

function showToast(message, type = "info") {
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  toastContainer.appendChild(toast);
  setTimeout(() => {
    toast.remove();
  }, 3200);
}

function setSidebarOpen(open) {
  sidebar.classList.toggle("open", open);
  sidebarBackdrop.classList.toggle("open", open);
}

sidebarToggleBtn?.addEventListener("click", () => setSidebarOpen(true));
closeSidebarBtn?.addEventListener("click", () => setSidebarOpen(false));
sidebarBackdrop?.addEventListener("click", () => setSidebarOpen(false));

function applyTheme(theme) {
  if (theme === "dark") {
    document.body.classList.add("dark");
  } else {
    document.body.classList.remove("dark");
  }
  themeSelect.value = theme === "dark" ? "dark" : "light";
}

function applyBackground(bgValue) {
  const isDark = document.body.classList.contains("dark");
  switch (bgValue) {
    case "pattern1":
      chatBox.style.background = isDark ? "#121318" : "#faf9f6";
      break;
    case "nature":
      chatBox.style.background = isDark ? "#0d1117" : "#f5f7fa";
      break;
    default:
      chatBox.style.background = "";
  }
}

// ------------------- Speech Synthesis (TTS) -------------------
function updateSpeakingUI(speaking) {
  if (stopSpeakBtn) {
    stopSpeakBtn.disabled = !speaking;
    stopSpeakBtn.classList.toggle("speaking", speaking);
  }
  if (headerStopSpeakBtn) {
    headerStopSpeakBtn.style.display = speaking ? "inline-flex" : "none";
  }
}

function stopSpeaking() {
  if ("speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch (_e) {
      // ignore
    }
  }
  updateSpeakingUI(false);
}

function stripMarkdownForSpeech(text) {
  return (text || "")
    .replace(/```[\s\S]*?```/g, " code block omitted ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/[#*_>|]/g, " ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

function speakText(text, force = false) {
  if (!force && (!ttsToggle || !ttsToggle.checked)) return;
  if (!("speechSynthesis" in window)) return;
  const clean = stripMarkdownForSpeech(text);
  if (!clean) return;
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(clean);
    utterance.lang = SPEECH_LANG_MAP[selectedLang] || "en-US";
    utterance.onstart = () => updateSpeakingUI(true);
    utterance.onend = () => updateSpeakingUI(false);
    utterance.onerror = () => updateSpeakingUI(false);
    updateSpeakingUI(true);
    window.speechSynthesis.speak(utterance);
  } catch (_e) {
    updateSpeakingUI(false);
  }
}

stopSpeakBtn?.addEventListener("click", stopSpeaking);
headerStopSpeakBtn?.addEventListener("click", stopSpeaking);

// ------------------- Safe DOM Markdown + Syntax Highlighting -------------------
const CODE_TOKEN_RE =
  /(\/\/[^\n]*|#[^\n]*|\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b\d+(?:\.\d+)?\b|\b(?:def|class|return|import|from|as|if|elif|else|for|while|try|except|finally|with|yield|async|await|const|let|var|function|export|default|true|false|null|None|True|False|SELECT|FROM|WHERE|JOIN|GROUP|BY|INSERT|UPDATE|DELETE)\b)/g;

function highlightCodeInto(codeEl, rawCode) {
  codeEl.textContent = "";
  let lastIndex = 0;
  CODE_TOKEN_RE.lastIndex = 0;
  let match;
  while ((match = CODE_TOKEN_RE.exec(rawCode)) !== null) {
    if (match.index > lastIndex) {
      codeEl.appendChild(document.createTextNode(rawCode.slice(lastIndex, match.index)));
    }
    const tok = match[0];
    const span = document.createElement("span");
    if (tok.startsWith("//") || tok.startsWith("#") || tok.startsWith("/*")) {
      span.className = "tok-cmt";
    } else if (tok.startsWith('"') || tok.startsWith("'") || tok.startsWith("`")) {
      span.className = "tok-str";
    } else if (/^\d/.test(tok)) {
      span.className = "tok-num";
    } else {
      span.className = "tok-kw";
    }
    span.textContent = tok;
    codeEl.appendChild(span);
    lastIndex = CODE_TOKEN_RE.lastIndex;
  }
  if (lastIndex < rawCode.length) {
    codeEl.appendChild(document.createTextNode(rawCode.slice(lastIndex)));
  }
}

function appendInlineMarkdown(parent, text) {
  const inlineRe =
    /(`[^`]+`|\*\*[^\s*\n](?:[^*\n]*[^\s*\n])?\*\*|(?<![A-Za-z0-9_])__[^\s_\n](?:[^_\n]*[^\s_\n])?__(?![A-Za-z0-9_])|\*[^\s*\n](?:[^*\n]*[^\s*\n])?\*|(?<![A-Za-z0-9_])_[^\s_\n](?:[^_\n]*[^\s_\n])?_(?![A-Za-z0-9_])|\[[^\]]+\]\((https?:\/\/[^\s)]+)\))/g;
  let last = 0;
  let m;
  while ((m = inlineRe.exec(text)) !== null) {
    if (m.index > last) {
      parent.appendChild(document.createTextNode(text.slice(last, m.index)));
    }
    const token = m[0];
    if (token.startsWith("`")) {
      const code = document.createElement("code");
      code.className = "inline-code";
      code.textContent = token.slice(1, -1);
      parent.appendChild(code);
    } else if (token.startsWith("**") || token.startsWith("__")) {
      const strong = document.createElement("strong");
      strong.textContent = token.slice(2, -2);
      parent.appendChild(strong);
    } else if (token.startsWith("*") || token.startsWith("_")) {
      const em = document.createElement("em");
      em.textContent = token.slice(1, -1);
      parent.appendChild(em);
    } else if (token.startsWith("[")) {
      const closeIdx = token.indexOf("](");
      const label = token.slice(1, closeIdx);
      const href = token.slice(closeIdx + 2, -1);
      if (/^https?:\/\//i.test(href)) {
        const a = document.createElement("a");
        a.href = href;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = label;
        parent.appendChild(a);
      } else {
        parent.appendChild(document.createTextNode(token));
      }
    }
    last = inlineRe.lastIndex;
  }
  if (last < text.length) {
    parent.appendChild(document.createTextNode(text.slice(last)));
  }
}

function buildCodeBlockNode(lang, codeText) {
  const wrap = document.createElement("div");
  wrap.className = "code-block";

  const header = document.createElement("div");
  header.className = "code-header";
  const langSpan = document.createElement("span");
  langSpan.textContent = lang || "code";

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "copy-code-btn";
  copyBtn.textContent = "Copy";
  copyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(codeText);
      copyBtn.textContent = "Copied!";
      setTimeout(() => {
        copyBtn.textContent = "Copy";
      }, 1600);
    } catch (_e) {
      showToast("Could not copy code.", "error");
    }
  });

  header.appendChild(langSpan);
  header.appendChild(copyBtn);

  const pre = document.createElement("pre");
  const code = document.createElement("code");
  highlightCodeInto(code, codeText);
  pre.appendChild(code);

  wrap.appendChild(header);
  wrap.appendChild(pre);
  return wrap;
}

function isTableRow(line) {
  const trimmed = line.trim();
  return trimmed.startsWith("|") && trimmed.endsWith("|") && trimmed.length > 2;
}

function isTableSeparator(line) {
  return /^\|(?:\s*:?-{2,}:?\s*\|)+$/.test(line.trim());
}

function parseTableCells(line) {
  return line
    .trim()
    .slice(1, -1)
    .split("|")
    .map((c) => c.trim());
}

function renderMarkdownBlocks(container, text) {
  const lines = (text || "").replace(/\r\n/g, "\n").split("\n");
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Fenced code block
    const fenceMatch = trimmed.match(/^```([a-zA-Z0-9_+#.-]*)(?:\s.*)?$/);
    if (fenceMatch) {
      const lang = fenceMatch[1] || "code";
      const codeLines = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      container.appendChild(buildCodeBlockNode(lang, codeLines.join("\n")));
      continue;
    }

    // Heading (h1-h6)
    const headingMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
    if (headingMatch) {
      const level = Math.min(6, headingMatch[1].length + 2);
      const h = document.createElement(`h${level}`);
      appendInlineMarkdown(h, headingMatch[2]);
      container.appendChild(h);
      i++;
      continue;
    }

    // Horizontal rule
    if (/^(-{3,}|\*{3,})$/.test(trimmed)) {
      container.appendChild(document.createElement("hr"));
      i++;
      continue;
    }

    // Table
    if (
      i + 1 < lines.length &&
      isTableRow(lines[i]) &&
      isTableSeparator(lines[i + 1])
    ) {
      const tableWrap = document.createElement("div");
      tableWrap.className = "md-table-wrap";
      const table = document.createElement("table");

      const thead = document.createElement("thead");
      const headTr = document.createElement("tr");
      parseTableCells(lines[i]).forEach((cell) => {
        const th = document.createElement("th");
        appendInlineMarkdown(th, cell);
        headTr.appendChild(th);
      });
      thead.appendChild(headTr);
      table.appendChild(thead);

      i += 2;
      const tbody = document.createElement("tbody");
      while (i < lines.length && isTableRow(lines[i])) {
        const tr = document.createElement("tr");
        parseTableCells(lines[i]).forEach((cell) => {
          const td = document.createElement("td");
          appendInlineMarkdown(td, cell);
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
        i++;
      }
      table.appendChild(tbody);
      tableWrap.appendChild(table);
      container.appendChild(tableWrap);
      continue;
    }

    // Blockquote
    if (trimmed.startsWith("> ")) {
      const bq = document.createElement("blockquote");
      const quoteLines = [];
      while (i < lines.length && lines[i].trim().startsWith("> ")) {
        quoteLines.push(lines[i].trim().slice(2));
        i++;
      }
      appendInlineMarkdown(bq, quoteLines.join(" "));
      container.appendChild(bq);
      continue;
    }

    // Unordered list
    if (/^[-*•]\s+/.test(trimmed)) {
      const ul = document.createElement("ul");
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        const li = document.createElement("li");
        appendInlineMarkdown(li, lines[i].trim().replace(/^[-*•]\s+/, ""));
        ul.appendChild(li);
        i++;
      }
      container.appendChild(ul);
      continue;
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const ol = document.createElement("ol");
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        const li = document.createElement("li");
        appendInlineMarkdown(li, lines[i].trim().replace(/^\d+\.\s+/, ""));
        ol.appendChild(li);
        i++;
      }
      container.appendChild(ol);
      continue;
    }

    // Paragraph (collect consecutive plain lines)
    const paraLines = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].trim().startsWith("```") &&
      !/^#{1,6}\s+/.test(lines[i].trim()) &&
      !/^(-{3,}|\*{3,})$/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !lines[i].trim().startsWith("> ") &&
      !(i + 1 < lines.length && isTableRow(lines[i]) && isTableSeparator(lines[i + 1]))
    ) {
      paraLines.push(lines[i]);
      i++;
    }
    const p = document.createElement("p");
    paraLines.forEach((pLine, idx) => {
      if (idx > 0) p.appendChild(document.createElement("br"));
      appendInlineMarkdown(p, pLine);
    });
    container.appendChild(p);
  }
}

function renderMarkdownSafe(container, text) {
  container.textContent = "";
  container.classList.add("md-body");
  const segments = [];
  // Split around unclosed code block gracefully while streaming
  renderMarkdownBlocks(container, text);
  return segments;
}

// ------------------- Empty Welcome State -------------------
function showEmptyState() {
  chatBox.textContent = "";
  const box = document.createElement("div");
  box.className = "empty-state";

  const h3 = document.createElement("h3");
  h3.textContent = "Welcome to Polyglot AI";

  const p = document.createElement("p");
  p.textContent =
    "Ask anything in English, Hindi, French, German, or Tamil — or upload a PDF/TXT file in the sidebar for summarization and follow-up Q&A.";

  const chips = document.createElement("div");
  chips.className = "prompt-chips";

  const suggestions = [
    "What is the current date and time?",
    "Weather in New Delhi today",
    "Explain Python async/await with a code example",
    "Summarize the uploaded document",
  ];
  suggestions.forEach((s) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "prompt-chip";
    btn.textContent = s;
    btn.addEventListener("click", () => {
      userInput.value = s;
      sendMessage();
    });
    chips.appendChild(btn);
  });

  box.appendChild(h3);
  box.appendChild(p);
  box.appendChild(chips);
  chatBox.appendChild(box);
}

function removeEmptyState() {
  const empty = chatBox.querySelector(".empty-state");
  if (empty) empty.remove();
}

// ------------------- Message Rendering -------------------
function createMessageElement(sender, text, ts = null, msgId = null) {
  removeEmptyState();
  const wrapper = document.createElement("div");
  wrapper.className = sender === "user" ? "user-msg" : "bot-msg";
  if (msgId) wrapper.dataset.msgId = String(msgId);

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";

  const msgText = document.createElement("div");
  msgText.className = "msg-text";
  if (sender === "bot") {
    renderMarkdownSafe(msgText, text);
  } else {
    msgText.textContent = text;
  }

  const meta = document.createElement("div");
  meta.className = "msg-meta";

  const timeEl = document.createElement("span");
  timeEl.className = "timestamp";
  const time = ts ? new Date(ts) : new Date();
  timeEl.textContent = time.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  const actions = document.createElement("div");
  actions.className = "msg-actions";

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "mini-icon-btn";
  copyBtn.title = "Copy message";
  copyBtn.appendChild(makeSvgIcon("copy"));
  copyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(msgText.dataset.rawText || text);
      showToast("Message copied!", "success");
    } catch (_e) {
      showToast("Copy failed", "error");
    }
  });
  actions.appendChild(copyBtn);

  if (sender === "bot") {
    const speakBtn = document.createElement("button");
    speakBtn.type = "button";
    speakBtn.className = "mini-icon-btn";
    speakBtn.title = "Read aloud";
    speakBtn.appendChild(makeSvgIcon("speak"));
    speakBtn.addEventListener("click", () => {
      speakText(msgText.dataset.rawText || text, true);
    });
    actions.appendChild(speakBtn);
  }

  const delBtn = document.createElement("button");
  delBtn.type = "button";
  delBtn.className = "mini-icon-btn danger";
  delBtn.title = "Delete message";
  delBtn.appendChild(makeSvgIcon("trash"));
  delBtn.addEventListener("click", async () => {
    const id = wrapper.dataset.msgId;
    if (!id) return;
    try {
      const res = await fetch(`/messages/${id}`, {
        method: "DELETE",
        headers: { "X-CSRF-Token": csrfToken },
      });
      if (res.ok) {
        wrapper.remove();
        chatMessages = chatMessages.filter((m) => String(m.id) !== String(id));
        if (chatMessages.length === 0) showEmptyState();
        showToast("Message deleted");
      }
    } catch (_e) {
      showToast("Failed to delete message", "error");
    }
  });
  actions.appendChild(delBtn);

  msgText.dataset.rawText = text;
  meta.appendChild(timeEl);
  meta.appendChild(actions);

  bubble.appendChild(msgText);
  bubble.appendChild(meta);
  wrapper.appendChild(bubble);
  chatBox.appendChild(wrapper);
  chatBox.scrollTop = chatBox.scrollHeight;

  return { wrapper, msgText, timeEl };
}

function showMessage(sender, text, ts = null, skipPush = false, msgId = null) {
  const time = ts ? new Date(ts) : new Date();
  const els = createMessageElement(sender, text, time.toISOString(), msgId);
  if (!skipPush) {
    chatMessages.push({
      id: msgId,
      sender,
      text,
      timestamp: time.toISOString(),
    });
  }
  return els;
}

// ------------------- Multi-Chat Conversations & Docs -------------------
function renderConversations() {
  conversationList.textContent = "";
  if (!conversations.length) {
    const empty = document.createElement("div");
    empty.style.fontSize = "0.8rem";
    empty.style.color = "var(--text-muted)";
    empty.style.padding = "6px 4px";
    empty.textContent = "No threads yet. Start chatting!";
    conversationList.appendChild(empty);
    return;
  }

  conversations.forEach((conv) => {
    const item = document.createElement("div");
    item.className = `conv-item${conv.id === activeConvId ? " active" : ""}`;
    item.setAttribute("role", "listitem");

    const titleSpan = document.createElement("span");
    titleSpan.className = "conv-title";
    titleSpan.textContent = conv.title;
    titleSpan.title = conv.title;

    const actions = document.createElement("div");
    actions.className = "conv-actions";

    const renameBtn = document.createElement("button");
    renameBtn.type = "button";
    renameBtn.className = "mini-icon-btn";
    renameBtn.title = "Rename chat";
    renameBtn.appendChild(makeSvgIcon("edit"));
    renameBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const nextTitle = prompt("Rename conversation:", conv.title);
      if (!nextTitle || !nextTitle.trim()) return;
      const res = await fetch(`/conversations/${conv.id}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify({ title: nextTitle.trim() }),
      });
      if (res.ok) {
        const updated = await res.json();
        conv.title = updated.title;
        if (conv.id === activeConvId) {
          activeConvTitle.textContent = updated.title;
        }
        renderConversations();
      }
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "mini-icon-btn danger";
    delBtn.title = "Delete chat";
    delBtn.appendChild(makeSvgIcon("trash"));
    delBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm(`Delete "${conv.title}" permanently?`)) return;
      const res = await fetch(`/conversations/${conv.id}`, {
        method: "DELETE",
        headers: { "X-CSRF-Token": csrfToken },
      });
      if (res.ok) {
        conversations = conversations.filter((c) => c.id !== conv.id);
        if (activeConvId === conv.id) {
          activeConvId = conversations[0]?.id || null;
          if (activeConvId) {
            await selectConversation(activeConvId);
          } else {
            activeConvTitle.textContent = "New Chat";
            chatMessages = [];
            showEmptyState();
            renderDocs([]);
          }
        }
        renderConversations();
        showToast("Conversation deleted");
      }
    });

    actions.appendChild(renameBtn);
    actions.appendChild(delBtn);

    item.appendChild(titleSpan);
    item.appendChild(actions);
    item.addEventListener("click", () => {
      selectConversation(conv.id);
      setSidebarOpen(false);
    });
    conversationList.appendChild(item);
  });
}

function renderDocs(docs) {
  docList.textContent = "";
  if (!docs || !docs.length) {
    docsSection.style.display = "none";
    docCountBadge.style.display = "none";
    return;
  }
  docsSection.style.display = "flex";
  docCountBadge.style.display = "inline-flex";
  docCountBadge.textContent = `${docs.length} ${docs.length === 1 ? "doc" : "docs"}`;
  docs.forEach((d) => {
    const chip = document.createElement("div");
    chip.className = "doc-chip";
    chip.appendChild(makeSvgIcon("doc"));
    const nameSpan = document.createElement("span");
    nameSpan.textContent = d.filename;
    chip.appendChild(nameSpan);
    chip.title = `${d.filename} (${d.char_count} chars)`;
    docList.appendChild(chip);
  });
}

async function loadDocuments(convId) {
  if (!convId) {
    renderDocs([]);
    return;
  }
  try {
    const res = await fetch(`/conversations/${convId}/documents`);
    if (res.ok) {
      renderDocs(await res.json());
    }
  } catch (_e) {
    renderDocs([]);
  }
}

async function loadHistory(convId = null) {
  try {
    const url = convId ? `/history?conversation_id=${convId}` : "/history";
    const res = await fetch(url);
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    if (!res.ok) return;
    const arr = await res.json();
    chatBox.textContent = "";
    chatMessages = [];
    if (!arr.length) {
      showEmptyState();
      return;
    }
    arr.forEach((m) => {
      chatMessages.push(m);
      showMessage(m.sender, m.text, m.timestamp, true, m.id);
    });
  } catch (_err) {
    showToast("Could not load chat history", "error");
  }
}

async function selectConversation(convId) {
  activeConvId = convId;
  const conv = conversations.find((c) => c.id === convId);
  activeConvTitle.textContent = conv ? conv.title : "New Chat";
  renderConversations();
  await Promise.all([loadHistory(convId), loadDocuments(convId)]);
}

async function loadConversations() {
  try {
    const res = await fetch("/conversations");
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    if (!res.ok) return;
    conversations = await res.json();
    if (conversations.length > 0) {
      if (!activeConvId || !conversations.some((c) => c.id === activeConvId)) {
        activeConvId = conversations[0].id;
      }
      await selectConversation(activeConvId);
    } else {
      activeConvId = null;
      activeConvTitle.textContent = "New Chat";
      renderConversations();
      renderDocs([]);
      showEmptyState();
    }
  } catch (_e) {
    showEmptyState();
  }
}

newChatBtn?.addEventListener("click", async () => {
  try {
    const res = await fetch("/conversations", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({ title: "New Chat" }),
    });
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    if (!res.ok) return;
    const conv = await res.json();
    conversations.unshift(conv);
    await selectConversation(conv.id);
    setSidebarOpen(false);
    userInput.focus();
  } catch (_e) {
    showToast("Could not create new chat", "error");
  }
});

// ------------------- Streaming Chat Send -------------------
async function sendMessage() {
  const text = userInput.value.trim();
  if (!text || isSending) return;

  isSending = true;
  sendBtn.disabled = true;
  userInput.value = "";
  userInput.style.height = "auto";

  const userEls = showMessage("user", text);
  typingLabel.textContent = "Polyglot AI is thinking...";
  typingEl.style.display = "flex";

  let botEls = null;
  let streamedReply = "";

  try {
    const res = await fetch("/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({
        message: text,
        lang: selectedLang,
        conversation_id: activeConvId,
        stream: true,
      }),
    });

    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }

    const contentType = res.headers.get("Content-Type") || "";
    if (!res.ok || !contentType.includes("text/event-stream")) {
      const data = await res.json().catch(() => ({}));
      typingEl.style.display = "none";
      if (res.ok && data.reply) {
        if (data.conversation_id) {
          activeConvId = data.conversation_id;
          const existing = conversations.find((c) => c.id === activeConvId);
          if (!existing) {
            conversations.unshift({
              id: activeConvId,
              title: data.conversation_title || "New Chat",
              message_count: 2,
              document_count: 0,
            });
          } else if (data.conversation_title) {
            existing.title = data.conversation_title;
          }
          activeConvTitle.textContent = data.conversation_title || activeConvTitle.textContent;
          renderConversations();
        }
        if (data.user_message_id && userEls?.wrapper) {
          userEls.wrapper.dataset.msgId = String(data.user_message_id);
          const localUserMsg = chatMessages.find((m) => m.sender === "user" && !m.id && m.text === text);
          if (localUserMsg) localUserMsg.id = data.user_message_id;
        }
        showMessage("bot", data.reply, null, false, data.bot_message_id);
        speakText(data.reply);
      } else {
        showMessage("bot", "Error: " + (data.error || `Request failed (${res.status})`));
      }
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    const handleSseBlock = (rawBlock) => {
      const lines = rawBlock.split("\n");
      let eventName = "message";
      const dataLines = [];
      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) return;
      let payload;
      try {
        payload = JSON.parse(dataLines.join("\n"));
      } catch (_e) {
        return;
      }

      if (eventName === "meta") {
        if (payload.conversation_id) {
          activeConvId = payload.conversation_id;
          const existing = conversations.find((c) => c.id === activeConvId);
          if (!existing) {
            conversations.unshift({
              id: activeConvId,
              title: payload.conversation_title || "New Chat",
              message_count: 0,
              document_count: 0,
            });
          } else if (payload.conversation_title) {
            existing.title = payload.conversation_title;
          }
          activeConvTitle.textContent = payload.conversation_title || activeConvTitle.textContent;
          renderConversations();
        }
      } else if (eventName === "chunk") {
        typingEl.style.display = "none";
        if (!botEls) {
          botEls = createMessageElement("bot", "", null, null);
        }
        streamedReply += payload.text || "";
        botEls.msgText.dataset.rawText = streamedReply;
        renderMarkdownSafe(botEls.msgText, streamedReply);
        chatBox.scrollTop = chatBox.scrollHeight;
      } else if (eventName === "done") {
        typingEl.style.display = "none";
        const finalText = payload.reply || streamedReply;
        if (!botEls) {
          botEls = createMessageElement("bot", finalText, null, payload.bot_message_id);
        } else {
          botEls.msgText.dataset.rawText = finalText;
          renderMarkdownSafe(botEls.msgText, finalText);
          if (payload.bot_message_id) {
            botEls.wrapper.dataset.msgId = String(payload.bot_message_id);
          }
        }
        if (payload.user_message_id && userEls?.wrapper) {
          userEls.wrapper.dataset.msgId = String(payload.user_message_id);
          const localUserMsg = chatMessages.find((m) => m.sender === "user" && !m.id && m.text === text);
          if (localUserMsg) localUserMsg.id = payload.user_message_id;
        }
        chatMessages.push({
          id: payload.bot_message_id || null,
          sender: "bot",
          text: finalText,
          timestamp: new Date().toISOString(),
        });
        speakText(finalText);
      } else if (eventName === "error") {
        typingEl.style.display = "none";
        showMessage("bot", "Error: " + (payload.error || "Streaming failed"));
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";
      for (const blk of blocks) {
        if (blk.trim()) handleSseBlock(blk);
      }
    }
    if (buffer.trim()) {
      handleSseBlock(buffer);
    }
  } catch (_err) {
    typingEl.style.display = "none";
    showMessage("bot", "Network error while contacting Polyglot AI.");
  } finally {
    typingEl.style.display = "none";
    isSending = false;
    sendBtn.disabled = false;
    userInput.focus();
  }
}

sendBtn.addEventListener("click", sendMessage);
userInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});
userInput.addEventListener("input", () => {
  userInput.style.height = "auto";
  userInput.style.height = Math.min(140, userInput.scrollHeight) + "px";
});

// ------------------- Preferences -------------------
themeSelect.addEventListener("change", () => {
  applyTheme(themeSelect.value);
  applyBackground(bgSelect.value);
  fetch("/prefs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrfToken,
    },
    body: JSON.stringify({ theme: themeSelect.value }),
  });
});

bgSelect.addEventListener("change", () => {
  localStorage.setItem(`bg_${currentUsername}`, bgSelect.value);
  applyBackground(bgSelect.value);
});

langSelect.addEventListener("change", () => {
  selectedLang = langSelect.value;
  if (recognition) {
    recognition.lang = SPEECH_LANG_MAP[selectedLang] || "en-US";
  }
  fetch("/prefs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrfToken,
    },
    body: JSON.stringify({ preferred_lang: selectedLang }),
  });
});

// ------------------- Voice Input (Web Speech + Real-Time MediaRecorder Fallback) -------------------
let mediaRecorder = null;
let mediaStream = null;
let audioChunks = [];
let forceMediaRecorder = false;
let speechBaseText = "";
let liveTranscribeInFlight = false;
let liveChunkAbort = false;
const DEFAULT_INPUT_PLACEHOLDER = userInput.placeholder || "Message Polyglot AI...";

function setVoiceState(active) {
  listening = active;
  voiceBtn.classList.toggle("recording", active);
  voiceBtn.title = active ? "Stop voice input" : "Voice input";
  voiceBtn.setAttribute("aria-label", active ? "Stop voice input" : "Voice input");
  userInput.placeholder = active ? "Listening... speak now" : DEFAULT_INPUT_PLACEHOLDER;
}

async function sendAudioForTranscription(blob) {
  const form = new FormData();
  form.append("audio", blob, "voice.webm");
  form.append("lang", selectedLang);

  const res = await fetch("/transcribe", {
    method: "POST",
    headers: { "X-CSRF-Token": csrfToken },
    body: form,
  });
  if (res.status === 401) {
    window.location.href = "/login";
    return null;
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Transcription error (${res.status})`);
  }
  return (data.text || "").trim();
}

async function transcribeLiveAccumulated(mimeType) {
  if (liveTranscribeInFlight || liveChunkAbort || !audioChunks.length) return;
  const snapshot = new Blob(audioChunks, { type: mimeType });
  if (snapshot.size < 600) return;

  liveTranscribeInFlight = true;
  try {
    const text = await sendAudioForTranscription(snapshot);
    if (text && !liveChunkAbort) {
      userInput.value = [speechBaseText, text].filter(Boolean).join(" ");
      userInput.dispatchEvent(new Event("input"));
    }
  } catch (_e) {
    // ignore transient interim errors; final pass on stop handles errors
  } finally {
    liveTranscribeInFlight = false;
  }
}

async function startMediaRecorderCapture() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
    showToast("Microphone capture is not supported in this browser.", "error");
    setVoiceState(false);
    return;
  }

  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (err) {
    const name = err?.name || "";
    if (name === "NotAllowedError" || name === "PermissionDeniedError") {
      showToast("Microphone permission denied. Allow mic access in browser settings.", "error");
    } else if (name === "NotFoundError" || name === "DevicesNotFoundError") {
      showToast("No microphone device found.", "error");
    } else {
      showToast("Could not access microphone.", "error");
    }
    setVoiceState(false);
    return;
  }

  speechBaseText = userInput.value.trim();
  audioChunks = [];
  liveChunkAbort = false;
  const preferredMime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"].find(
    (m) => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)
  );
  mediaRecorder = preferredMime
    ? new MediaRecorder(mediaStream, { mimeType: preferredMime })
    : new MediaRecorder(mediaStream);

  const activeMime = mediaRecorder?.mimeType || "audio/webm";

  mediaRecorder.ondataavailable = (ev) => {
    if (ev.data && ev.data.size > 0) {
      audioChunks.push(ev.data);
      if (listening && !liveChunkAbort) {
        transcribeLiveAccumulated(activeMime);
      }
    }
  };

  mediaRecorder.onstop = async () => {
    liveChunkAbort = true;
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    setVoiceState(false);

    if (!audioChunks.length) {
      typingEl.style.display = "none";
      showToast("No audio recorded.", "error");
      return;
    }

    const fullBlob = new Blob(audioChunks, { type: activeMime });
    audioChunks = [];
    if (fullBlob.size < 250) {
      typingEl.style.display = "none";
      showToast("Recording was too short. Please speak clearly.", "error");
      return;
    }

    typingLabel.textContent = "Finalizing voice input...";
    typingEl.style.display = "flex";
    voiceBtn.disabled = true;

    try {
      const text = await sendAudioForTranscription(fullBlob);
      if (text) {
        userInput.value = [speechBaseText, text].filter(Boolean).join(" ");
        userInput.dispatchEvent(new Event("input"));
        userInput.focus();
      } else {
        showToast("No speech detected.", "info");
      }
    } catch (err) {
      showToast(err.message || "Could not recognize speech.", "error");
    } finally {
      typingEl.style.display = "none";
      voiceBtn.disabled = false;
    }
  };

  // Emit chunks every 2.2s so text appears in real time while speaking
  mediaRecorder.start(2200);
  setVoiceState(true);
  typingLabel.textContent = "Listening... speak now (click mic to stop)";
  typingEl.style.display = "flex";
}

function stopMediaRecorderCapture() {
  liveChunkAbort = true;
  if (mediaRecorder && mediaRecorder.state !== "inactive") {
    mediaRecorder.stop();
  } else {
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    typingEl.style.display = "none";
    setVoiceState(false);
  }
}

const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SpeechRec) {
  recognition = new SpeechRec();
  recognition.lang = SPEECH_LANG_MAP[selectedLang] || navigator.language || "en-US";
  recognition.interimResults = true;
  recognition.continuous = true;

  recognition.onresult = (e) => {
    let finalPart = "";
    let interimPart = "";
    for (let i = 0; i < e.results.length; i++) {
      const piece = e.results[i][0]?.transcript || "";
      if (e.results[i].isFinal) {
        finalPart += piece + " ";
      } else {
        interimPart += piece;
      }
    }
    const live = (finalPart + interimPart).trim();
    userInput.value = [speechBaseText, live].filter(Boolean).join(" ");
    userInput.dispatchEvent(new Event("input"));
    userInput.focus();
  };

  recognition.onerror = (e) => {
    const code = e?.error || "";
    setVoiceState(false);
    typingEl.style.display = "none";
    if (code === "network" || code === "service-not-allowed") {
      // Browser lacks cloud speech service: auto-switch to real-time MediaRecorder transcription
      forceMediaRecorder = true;
      startMediaRecorderCapture();
      return;
    }
    if (code === "not-allowed") {
      showToast("Microphone permission denied. Allow mic access in browser settings.", "error");
    } else if (code === "audio-capture") {
      showToast("No microphone device found.", "error");
    } else if (code === "no-speech") {
      showToast("No speech detected. Try speaking closer to the mic.", "info");
    } else if (code && code !== "aborted") {
      showToast(`Voice input error: ${code}`, "error");
    }
  };

  recognition.onend = () => {
    if (!mediaRecorder || mediaRecorder.state === "inactive") {
      typingEl.style.display = "none";
      setVoiceState(false);
    }
  };
}

if (voiceBtn) {
  const hasAnyMicSupport =
    Boolean(SpeechRec) ||
    Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && typeof MediaRecorder !== "undefined");

  if (!hasAnyMicSupport) {
    voiceBtn.disabled = true;
    voiceBtn.title = "Voice input is not supported in this browser";
  } else {
    voiceBtn.addEventListener("click", () => {
      stopSpeaking();
      if (listening) {
        if (mediaRecorder && mediaRecorder.state !== "inactive") {
          stopMediaRecorderCapture();
        } else if (recognition) {
          try {
            recognition.stop();
          } catch (_e) {
            // ignore
          }
          typingEl.style.display = "none";
          setVoiceState(false);
        }
        return;
      }

      if (!recognition || forceMediaRecorder) {
        startMediaRecorderCapture();
        return;
      }

      speechBaseText = userInput.value.trim();
      recognition.lang = SPEECH_LANG_MAP[selectedLang] || navigator.language || "en-US";
      try {
        recognition.start();
        setVoiceState(true);
        typingLabel.textContent = "Listening... speak now (click mic to stop)";
        typingEl.style.display = "flex";
      } catch (_e) {
        forceMediaRecorder = true;
        startMediaRecorderCapture();
      }
    });
  }
}

// ------------------- Document Upload & Q&A -------------------
async function handleFileUpload(fi) {
  if (!fi) return;

  const form = new FormData();
  form.append("file", fi);
  if (activeConvId) {
    form.append("conversation_id", String(activeConvId));
  }
  typingLabel.textContent = `Reading and summarizing ${fi.name}...`;
  typingEl.style.display = "flex";
  if (attachBtn) attachBtn.disabled = true;

  try {
    const res = await fetch("/upload", {
      method: "POST",
      headers: { "X-CSRF-Token": csrfToken },
      body: form,
    });

    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }

    const data = await res.json();
    typingEl.style.display = "none";

    if (res.ok && data.summary) {
      if (data.conversation_id) {
        activeConvId = data.conversation_id;
        const existing = conversations.find((c) => c.id === activeConvId);
        if (!existing) {
          conversations.unshift({
            id: activeConvId,
            title: data.conversation_title || "Doc Chat",
          });
        } else if (data.conversation_title) {
          existing.title = data.conversation_title;
        }
        activeConvTitle.textContent = data.conversation_title || activeConvTitle.textContent;
        renderConversations();
        loadDocuments(activeConvId);
      }
      showMessage("user", `Uploaded file: ${data.filename || fi.name}`, null, false, data.user_message_id);
      showMessage("bot", "Summary:\n" + data.summary, null, false, data.bot_message_id);
      showToast("Document indexed for follow-up Q&A!", "success");
    } else {
      showMessage("bot", "Upload error: " + (data.error || "unknown"));
      showToast(data.error || "Upload failed", "error");
    }
  } catch (_err) {
    typingEl.style.display = "none";
    showMessage("bot", "Upload failed due to a network error.");
    showToast("Upload failed", "error");
  } finally {
    fileInput.value = "";
    if (attachBtn) attachBtn.disabled = false;
  }
}

attachBtn?.addEventListener("click", () => {
  fileInput?.click();
});

fileInput?.addEventListener("change", () => {
  const fi = fileInput.files?.[0];
  if (fi) handleFileUpload(fi);
});

// ------------------- Download & Clear -------------------
downloadBtn.addEventListener("click", () => {
  if (chatMessages.length === 0) {
    showToast("No chat messages to save.", "error");
    return;
  }
  let txt = `Polyglot AI — ${activeConvTitle.textContent}\n\n`;
  chatMessages.forEach((it) => {
    const t = new Date(it.timestamp).toLocaleTimeString();
    txt += `[${t}] ${it.sender.toUpperCase()}: ${it.text}\n\n`;
  });
  const blob = new Blob([txt], { type: "text/plain" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "chat_history.txt";
  a.click();
  URL.revokeObjectURL(a.href);
});

clearBtn.addEventListener("click", async () => {
  if (!activeConvId && chatMessages.length === 0) {
    showToast("Conversation is already empty.");
    return;
  }
  if (!confirm("Clear all messages and attached docs in this conversation?")) return;
  try {
    const res = await fetch("/history/clear", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({ conversation_id: activeConvId }),
    });
    if (res.ok) {
      chatMessages = [];
      showEmptyState();
      renderDocs([]);
      showToast("Conversation cleared");
    }
  } catch (_err) {
    showToast("Failed to clear conversation", "error");
  }
});

// ------------------- Change Password Modal -------------------
function openPasswordModal() {
  passwordModalError.style.display = "none";
  passwordModalError.textContent = "";
  changePasswordForm.reset();
  passwordModal.style.display = "flex";
  currentPasswordInput.focus();
}

function closePasswordModal() {
  passwordModal.style.display = "none";
}

openPasswordModalBtn?.addEventListener("click", openPasswordModal);
closePasswordModalBtn?.addEventListener("click", closePasswordModal);
cancelPasswordModalBtn?.addEventListener("click", closePasswordModal);
passwordModal?.addEventListener("click", (e) => {
  if (e.target === passwordModal) closePasswordModal();
});

changePasswordForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  passwordModalError.style.display = "none";

  const current_password = currentPasswordInput.value;
  const new_password = newPasswordInput.value;
  const confirm_password = confirmPasswordInput.value;

  if (new_password.length < 8) {
    passwordModalError.textContent = "New password must be at least 8 characters.";
    passwordModalError.style.display = "block";
    return;
  }
  if (new_password !== confirm_password) {
    passwordModalError.textContent = "Passwords do not match.";
    passwordModalError.style.display = "block";
    return;
  }

  savePasswordBtn.disabled = true;
  try {
    const res = await fetch("/account/password", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({
        current_password,
        new_password,
        confirm_password,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      closePasswordModal();
      showToast("Password updated successfully!", "success");
    } else {
      passwordModalError.textContent = data.error || "Failed to update password.";
      passwordModalError.style.display = "block";
    }
  } catch (_err) {
    passwordModalError.textContent = "Network error while updating password.";
    passwordModalError.style.display = "block";
  } finally {
    savePasswordBtn.disabled = false;
  }
});

// ------------------- Init -------------------
applyTheme(initialTheme);
langSelect.value = selectedLang;
const savedBg = localStorage.getItem(`bg_${currentUsername}`) || "none";
bgSelect.value = savedBg;
applyBackground(savedBg);
loadConversations();
