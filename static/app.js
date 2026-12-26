/* CampusMate 前端逻辑：SSE 流式对话、知识库管理、参考片段与工具时间线 */
(() => {
  'use strict';

  const $ = (selector) => document.querySelector(selector);

  const TOOL_LABELS = {
    search_knowledge_base: '知识库检索',
    calculator: '计算器',
    get_current_time: '当前时间',
    get_weather: '天气查询',
    save_note: '保存笔记',
    list_notes: '查看笔记',
    web_search: '联网搜索',
  };

  const QUICK_QUESTIONS = [
    '图书馆周六开放到几点？',
    '国家奖学金的申请条件和金额？',
    '宿舍空调坏了怎么报修？',
    '补考和重修有什么规定？',
    '学校游泳馆年卡多少钱？',
  ];

  const state = {
    sessionId: localStorage.getItem('campusmate_session') || crypto.randomUUID(),
    busy: false,
    current: null,
  };
  localStorage.setItem('campusmate_session', state.sessionId);

  const els = {
    chat: $('#chat'),
    messages: $('#messages'),
    emptyState: $('#emptyState'),
    quickGrid: $('#quickGrid'),
    form: $('#chatForm'),
    input: $('#messageInput'),
    sendBtn: $('#sendBtn'),
    docList: $('#docList'),
    fileInput: $('#fileInput'),
    btnRebuild: $('#btnRebuild'),
    btnNewSession: $('#btnNewSession'),
    statModel: $('#statModel'),
    statDocs: $('#statDocs'),
    statChunks: $('#statChunks'),
    statIndex: $('#statIndex'),
    connPill: $('#connPill'),
    sessionLabel: $('#sessionLabel'),
    toolList: $('#toolList'),
    webToggle: $('#webSearchToggle'),
    toast: $('#toast'),
  };

  /* ---------------- 基础工具 ---------------- */
  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[char]));
  }

  function renderMarkdown(text) {
    if (!text) return '';
    let html = escapeHtml(text);
    const codeBlocks = [];
    html = html.replace(/```([\s\S]*?)```/g, (_, code) => {
      codeBlocks.push(`<pre><code>${code.replace(/^\n+|\n+$/g, '')}</code></pre>`);
      return `\u0000BLOCK${codeBlocks.length - 1}\u0000`;
    });
    html = html.replace(/`([^`\n]+)`/g, '<code>$1</code>');
    html = html.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');

    html = html.split('\n').map((line) => {
      const lineText = line.trim();
      if (!lineText) return '';
      if (/^###\s+/.test(lineText)) return `<h4>${lineText.replace(/^###\s+/, '')}</h4>`;
      if (/^##?\s+/.test(lineText)) return `<h3>${lineText.replace(/^##?\s+/, '')}</h3>`;
      if (/^[-*]\s+/.test(lineText)) return `<div class="li">• ${lineText.replace(/^[-*]\s+/, '')}</div>`;
      if (/^\d+\.\s+/.test(lineText)) return `<div class="li">${lineText}</div>`;
      return `<p>${lineText}</p>`;
    }).join('');

    html = html.replace(/\u0000BLOCK(\d+)\u0000/g, (_, index) => codeBlocks[Number(index)]);
    return html;
  }

  function showToast(message, duration = 2600) {
    els.toast.textContent = message;
    els.toast.classList.add('show');
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => els.toast.classList.remove('show'), duration);
  }

  function scrollToBottom() {
    els.chat.scrollTop = els.chat.scrollHeight;
  }

  async function fetchJson(url, options) {
    const response = await fetch(url, options);
    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try {
        const data = await response.json();
        detail = data.detail || detail;
      } catch (error) { /* ignore */ }
      throw new Error(detail);
    }
    return response.json();
  }

  /* ---------------- 状态与知识库 ---------------- */
  async function refreshStatus() {
    try {
      const data = await fetchJson('/api/health');
      els.statModel.textContent = data.model;
      els.statModel.title = data.model;
      els.statDocs.textContent = data.documents;
      els.statChunks.textContent = data.chunks;
      els.statIndex.textContent = data.faiss ? 'FAISS' : 'NumPy';
      els.connPill.textContent = data.ark_key_configured ? '服务在线 · 模型已配置' : '服务在线 · 缺少 API Key';
      els.connPill.classList.toggle('warn', !data.ark_key_configured);
      els.connPill.classList.remove('off');
    } catch (error) {
      els.connPill.textContent = '服务离线';
      els.connPill.classList.add('off');
    }
  }

  async function refreshDocs() {
    try {
      const data = await fetchJson('/api/documents');
      const docs = data.documents || [];
      if (!docs.length) {
        els.docList.innerHTML = '<div class="empty-mini">暂无文档，请上传或重建索引</div>';
        return;
      }
      els.docList.innerHTML = docs.map((doc) => `
        <div class="doc-item">
          <div class="doc-main">
            <span class="doc-source ${doc.source === 'upload' ? 'upload' : ''}">${doc.source === 'upload' ? '上传' : '内置'}</span>
            <span class="doc-name" title="${escapeHtml(doc.filename)}">${escapeHtml(doc.filename)}</span>
          </div>
          <div class="doc-meta">
            <span>${doc.chunks} 切片</span>
            <button class="icon-btn" data-doc-id="${escapeHtml(doc.doc_id)}" title="删除文档" type="button">✕</button>
          </div>
        </div>`).join('');
    } catch (error) {
      els.docList.innerHTML = `<div class="empty-mini">加载失败：${escapeHtml(error.message)}</div>`;
    }
  }

  async function refreshTools() {
    try {
      const data = await fetchJson('/api/tools');
      const tools = data.tools || [];
      els.toolList.innerHTML = tools.map((tool) =>
        `<li title="${escapeHtml(tool.description)}">${escapeHtml(tool.label)}</li>`).join('');
    } catch (error) {
      els.toolList.innerHTML = '<li>工具列表加载失败</li>';
    }
  }

  async function uploadFile(file) {
    const formData = new FormData();
    formData.append('file', file);
    showToast(`正在上传并解析：${file.name}…`, 6000);
    try {
      const data = await fetchJson('/api/documents/upload', { method: 'POST', body: formData });
      showToast(`已入库：${data.filename}（新增 ${data.added_chunks} 个切片）`, 3500);
      await Promise.all([refreshDocs(), refreshStatus()]);
    } catch (error) {
      showToast(`上传失败：${error.message}`, 4000);
    }
  }

  async function rebuildIndex() {
    els.btnRebuild.disabled = true;
    showToast('正在重建索引，请稍候…', 5000);
    try {
      const data = await fetchJson('/api/documents/rebuild', { method: 'POST' });
      showToast(`重建完成：${data.stats.documents} 篇文档 / ${data.stats.chunks} 个切片`, 3200);
      await Promise.all([refreshDocs(), refreshStatus()]);
    } catch (error) {
      showToast(`重建失败：${error.message}`, 4000);
    } finally {
      els.btnRebuild.disabled = false;
    }
  }

  /* ---------------- 消息渲染 ---------------- */
  function hideEmptyState() {
    els.emptyState.classList.add('hidden');
  }

  function appendUserMessage(text) {
    const wrap = document.createElement('div');
    wrap.className = 'msg user';
    wrap.innerHTML = `
      <div class="msg-avatar">我</div>
      <div class="msg-body"><div class="bubble"><div class="msg-content">${renderMarkdown(text)}</div></div></div>`;
    els.messages.appendChild(wrap);
    scrollToBottom();
  }

  function appendAssistantShell() {
    const wrap = document.createElement('div');
    wrap.className = 'msg assistant';
    wrap.innerHTML = `
      <div class="msg-avatar">AI</div>
      <div class="msg-body">
        <div class="bubble">
          <div class="msg-content"><span class="typing"><i></i><i></i><i></i></span></div>
          <div class="panels"></div>
        </div>
      </div>`;
    els.messages.appendChild(wrap);
    scrollToBottom();
    return {
      el: wrap,
      content: wrap.querySelector('.msg-content'),
      panels: wrap.querySelector('.panels'),
      answer: '',
      tools: new Map(),
      toolLog: null,
      finalized: false,
    };
  }

  function renderReferences(msg, items) {
    const existing = msg.panels.querySelector('details.refs');
    if (existing) existing.remove();
    const details = document.createElement('details');
    details.className = 'refs';
    details.open = true;
    const body = items.length
      ? items.map((item, index) => `
        <div class="ref-item">
          <div class="ref-head">
            <span class="ref-index">[${index + 1}]</span>
            <span class="ref-file">${escapeHtml(item.filename)}</span>
            <span class="ref-score">相似度 ${Number(item.score).toFixed(3)}</span>
          </div>
          <p class="ref-text">${escapeHtml(item.snippet)}</p>
        </div>`).join('')
      : '<div class="ref-item"><p class="ref-text">未检索到相关片段</p></div>';
    details.innerHTML = `<summary>参考片段 · ${items.length} 条</summary><div class="ref-list">${body}</div>`;
    msg.panels.insertBefore(details, msg.panels.firstChild);
  }

  function formatArguments(raw) {
    if (!raw || raw === '{}') return '';
    try {
      return JSON.stringify(JSON.parse(raw), null, 1);
    } catch (error) {
      return String(raw);
    }
  }

  function addToolCall(msg, data) {
    if (!msg.toolLog) {
      msg.toolLog = document.createElement('div');
      msg.toolLog.className = 'tool-log';
      msg.toolLog.innerHTML = '<div class="tool-title">工具调用过程（Agent）</div>';
      msg.panels.appendChild(msg.toolLog);
    }
    const item = document.createElement('div');
    item.className = 'tool-item running';
    const args = formatArguments(data.arguments);
    item.innerHTML = `
      <div class="tool-row">
        <span class="tool-dot"></span>
        <span class="tool-name">${escapeHtml(TOOL_LABELS[data.name] || data.name)}</span>
        <span class="tool-status">运行中</span>
      </div>
      ${args ? `<pre class="tool-args">${escapeHtml(args)}</pre>` : ''}
      <div class="tool-result"></div>`;
    msg.toolLog.appendChild(item);
    msg.tools.set(data.id, item);
    scrollToBottom();
  }

  function completeToolCall(msg, data) {
    const item = msg.tools.get(data.id);
    if (!item) return;
    item.classList.remove('running');
    item.querySelector('.tool-status').textContent = '完成';
    item.querySelector('.tool-result').textContent = data.result || '（无返回内容）';
    scrollToBottom();
  }

  function showAssistantError(msg, message) {
    if (!msg) return;
    const banner = document.createElement('div');
    banner.className = 'error-banner';
    banner.textContent = `出错了：${message}`;
    msg.panels.appendChild(banner);
    finalizeAssistant(msg);
  }

  function finalizeAssistant(msg) {
    if (!msg || msg.finalized) return;
    msg.finalized = true;
    updateAssistantContent(msg);
    if (!msg.answer.trim()) {
      msg.content.innerHTML = '<span class="muted">（未返回内容）</span>';
    }
    scrollToBottom();
  }

  function updateAssistantContent(msg) {
    msg.content.innerHTML = msg.answer.trim()
      ? renderMarkdown(msg.answer)
      : '<span class="typing"><i></i><i></i><i></i></span>';
  }

  /* ---------------- SSE 对话 ---------------- */
  function parseSSEChunk(chunk, onEvent) {
    let event = 'message';
    const dataLines = [];
    for (const line of chunk.split(/\r?\n/)) {
      if (line.startsWith('event:')) event = line.slice(6).trim();
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
    }
    if (!dataLines.length) return;
    try {
      onEvent(event, JSON.parse(dataLines.join('\n')));
    } catch (error) {
      console.warn('无法解析 SSE 数据', chunk);
    }
  }

  async function consumeSSE(body, onEvent) {
    const reader = body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let separator = buffer.indexOf('\n\n');
      while (separator !== -1) {
        const chunk = buffer.slice(0, separator);
        buffer = buffer.slice(separator + 2);
        parseSSEChunk(chunk, onEvent);
        separator = buffer.indexOf('\n\n');
      }
    }
    if (buffer.trim()) parseSSEChunk(buffer, onEvent);
  }

  function handleChatEvent(event, data) {
    const msg = state.current;
    if (!msg) return;
    if (event === 'references') {
      renderReferences(msg, data.items || []);
    } else if (event === 'delta') {
      msg.answer += data.text || '';
      updateAssistantContent(msg);
      scrollToBottom();
    } else if (event === 'tool_call') {
      addToolCall(msg, data);
    } else if (event === 'tool_result') {
      completeToolCall(msg, data);
    } else if (event === 'done') {
      if (!msg.answer.trim() && data.answer) msg.answer = data.answer;
      finalizeAssistant(msg);
    } else if (event === 'error') {
      showAssistantError(msg, data.message || '模型调用失败');
    }
  }

  function setBusy(busy) {
    state.busy = busy;
    els.sendBtn.disabled = busy;
    els.sendBtn.textContent = busy ? '生成中…' : '发送';
  }

  async function sendMessage(rawText) {
    if (state.busy) return;
    const text = (rawText ?? els.input.value).trim();
    if (!text) return;

    els.input.value = '';
    autoGrowInput();
    hideEmptyState();
    appendUserMessage(text);
    const msg = appendAssistantShell();
    state.current = msg;
    setBusy(true);

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: state.sessionId,
          message: text,
          web_search: els.webToggle.checked,
        }),
      });
      if (!response.ok || !response.body) {
        const detail = await response.text();
        throw new Error(detail || `HTTP ${response.status}`);
      }
      await consumeSSE(response.body, handleChatEvent);
      finalizeAssistant(msg);
    } catch (error) {
      showAssistantError(msg, error.message || '请求失败');
    } finally {
      setBusy(false);
      state.current = null;
    }
  }

  /* ---------------- 会话与输入 ---------------- */
  function updateSessionLabel() {
    els.sessionLabel.textContent = `会话 ${state.sessionId.slice(0, 8)} · 保留最近 3 轮上下文`;
  }

  async function newSession() {
    if (state.busy) {
      showToast('正在生成回答，请稍后再开新会话');
      return;
    }
    try {
      await fetch(`/api/sessions/${encodeURIComponent(state.sessionId)}/reset`, { method: 'POST' });
    } catch (error) { /* 忽略重置失败 */ }
    state.sessionId = crypto.randomUUID();
    localStorage.setItem('campusmate_session', state.sessionId);
    els.messages.innerHTML = '';
    els.emptyState.classList.remove('hidden');
    updateSessionLabel();
    showToast('已创建新会话');
  }

  function autoGrowInput() {
    els.input.style.height = 'auto';
    els.input.style.height = `${Math.min(els.input.scrollHeight, 140)}px`;
  }

  function bindEvents() {
    els.form.addEventListener('submit', (event) => {
      event.preventDefault();
      sendMessage();
    });

    els.input.addEventListener('input', autoGrowInput);
    els.input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        sendMessage();
      }
    });

    els.quickGrid.addEventListener('click', (event) => {
      const button = event.target.closest('.quick-btn');
      if (button) sendMessage(button.textContent);
    });

    els.fileInput.addEventListener('change', () => {
      const file = els.fileInput.files && els.fileInput.files[0];
      if (file) uploadFile(file);
      els.fileInput.value = '';
    });

    els.btnRebuild.addEventListener('click', rebuildIndex);
    els.btnNewSession.addEventListener('click', newSession);

    els.docList.addEventListener('click', async (event) => {
      const button = event.target.closest('.icon-btn');
      if (!button) return;
      const docId = button.dataset.docId;
      if (!docId) return;
      if (!confirm('确定删除该文档在索引中的切片吗？（内置文档可通过「重建索引」恢复）')) return;
      try {
        await fetchJson(`/api/documents/${encodeURIComponent(docId)}`, { method: 'DELETE' });
        showToast('已删除文档');
        await Promise.all([refreshDocs(), refreshStatus()]);
      } catch (error) {
        showToast(`删除失败：${error.message}`);
      }
    });
  }

  function init() {
    els.quickGrid.innerHTML = QUICK_QUESTIONS
      .map((question) => `<button class="quick-btn" type="button">${escapeHtml(question)}</button>`)
      .join('');
    updateSessionLabel();
    bindEvents();
    refreshStatus();
    refreshDocs();
    refreshTools();
    setInterval(refreshStatus, 30000);
  }

  init();
})();
