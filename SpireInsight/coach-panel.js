(() => {
  const replay = document.getElementById('replay');
  const template = document.getElementById('coach-panel-template');
  if (!replay || !template || location.protocol === 'file:') return;

  const panel = template.content.firstElementChild.cloneNode(true);
  const find = selector => panel.querySelector(selector);
  const closeButton = find('.coach-close');
  const form = find('form');
  const question = find('textarea');
  const log = find('.coach-chat');
  const status = find('.coach-status');
  const sendButton = find('[type=submit]');
  const cancelButton = find('.coach-cancel');
  let active, opener, checking, pending;
  let ready = false;
  let history = [];

  function controls() {
    sendButton.disabled = !ready || !active || !!pending;
    cancelButton.hidden = !pending;
    form.setAttribute('aria-busy', String(!!pending));
  }

  function stop(message) {
    if (!pending) return;
    const request = pending;
    pending = null;
    request.controller.abort();
    request.bubble.remove();
    if (!question.value) question.value = request.text;
    if (message) status.textContent = message;
    controls();
  }

  function close(restoreFocus = true) {
    stop();
    checking?.abort();
    checking = null;
    panel.hidden = true;
    opener?.setAttribute('aria-expanded', 'false');
    if (restoreFocus) opener?.focus();
  }

  async function check() {
    checking?.abort();
    const controller = new AbortController();
    checking = controller;
    ready = false;
    controls();
    status.textContent = '正在读取本机 API 配置…';
    try {
      const response = await fetch('/coach-status', {signal: controller.signal});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (checking !== controller) return;
      ready = data.ready === true;
      status.textContent = ready
        ? `已配置 ${data.model || '模型'}`
        : data.message || '尚未配置模型。请编辑本机 private/coach.local.json。';
    } catch {
      if (checking === controller) status.textContent = '无法读取配置，请收起后重新打开教练。';
    } finally {
      if (checking === controller) {
        checking = null;
        controls();
      }
    }
  }

  function open() {
    panel.hidden = false;
    opener.setAttribute('aria-expanded', 'true');
    question.focus();
    check();
  }

  function bubble(title, text) {
    const message = document.createElement('div');
    message.className = 'coach-message';
    const name = document.createElement('strong');
    name.textContent = title;
    const body = document.createElement('p');
    body.textContent = text;
    message.append(name, body);
    log.append(message);
    log.scrollTop = log.scrollHeight;
    return message;
  }

  const toolNames = {
    compare_actions: '分支对照',
    probe_hp: '生命值试算',
    scan_hp: '生命敏感区间',
    probe_upgrade: '单卡升级试算'
  };

  function evidence(message, tools) {
    if (!Array.isArray(tools) || !tools.length) return;
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = `查看 ${tools.length} 项工具结果`;
    details.append(summary);
    for (const tool of tools) {
      if (!tool || typeof tool.name !== 'string') continue;
      const heading = document.createElement('h3');
      heading.textContent = toolNames[tool.name] || tool.name;
      const r = tool.result || {};
      const label = id => active.options.find(o => o.action === id)?.label || '#' + id;
      const result = document.createElement('p');
      if (r.error || r.status !== 'comparable') {
        result.textContent = r.error || r.summary || r.reason || '分支未全部对齐，无法比较战后生命。';
      } else if (r.summary && !['compare_actions','probe_hp'].includes(tool.name)) {
        result.textContent = r.summary;
      } else if (tool.name === 'probe_hp') {
        result.textContent = r.hp_before + ' 血首选「' + label(r.preferred_before) + '」，改为 ' +
          r.hp_after + ' 血后首选「' + label(r.preferred_after) + '」。' + r.limitations;
      } else if (tool.name === 'compare_actions') {
        result.textContent = r.worlds_matched + ' 对模拟的战后平均生命分别为「' +
          label(r.first_action_a) + '」' + r.hp.a + ' 和「' + label(r.first_action_b) + '」' +
          r.hp.b + '。' + r.limitations;
      }
      const raw = document.createElement('details');
      const title = document.createElement('summary');
      title.textContent = '查看原始数值';
      const data = document.createElement('pre');
      data.textContent = JSON.stringify(r, null, 2);
      raw.append(title, data);
      details.append(heading, result, raw);
    }
    message.append(details);
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    const text = question.value.trim();
    if (!text || text.length > 800 || !ready || !active || pending) return;
    const request = {
      controller: new AbortController(), text, bubble: bubble('你', text)
    };
    const payload = {
      index: active.index,
      trace_sha256: active.trace,
      question: text,
      history: history.slice(-4)
    };
    pending = request;
    question.value = '';
    status.textContent = '正在分析当前决策…';
    controls();
    try {
      const response = await fetch('/ask-coach', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload),
        signal: request.controller.signal
      });
      const data = await response.json();
      if (pending !== request) return;
      if (!response.ok || typeof data.answer !== 'string' || !data.answer.trim()) {
        status.textContent = typeof data.error === 'string' ? data.error : '暂未收到有效回复，请重试。';
        request.bubble.remove();
        if (!question.value) question.value = text;
        return;
      }
      evidence(bubble('AI 教练', data.answer), data.tools);
      if (!data.invalid) {
        history = [...history, {role: 'user', content: text},
          {role: 'assistant', content: data.answer.slice(0, 2000)}].slice(-4);
      }
      status.textContent = Number.isInteger(data.requests) ? `本次使用 ${data.requests} 次 API 请求。` : '';
    } catch {
      if (pending !== request) return;
      request.bubble.remove();
      if (!question.value) question.value = text;
      status.textContent = '连接中断，未收到回复。';
    } finally {
      if (pending === request) {
        pending = null;
        controls();
      }
    }
  });

  closeButton.addEventListener('click', () => close());
  cancelButton.addEventListener('click', () => {
    stop('已停止等待。已发出的请求可能计费。');
    question.focus();
  });
  panel.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
    }
  });
  new MutationObserver(() => {
    if (replay.hidden) close(false);
  }).observe(replay, {attributes: true, attributeFilter: ['hidden']});

  window.spireCoach = {
    select(index, trace, label, button, options) {
      if (!button) return;
      if (!panel.isConnected) replay.append(panel);
      opener = button;
      button.setAttribute('aria-expanded', String(!panel.hidden));
      button.addEventListener('click', () => panel.hidden ? open() : close());
      if (active?.index === index && active.trace === trace) return;
      stop();
      active = {index, trace, options};
      history = [];
      question.value = '';
      log.replaceChildren();
      find('.coach-context').textContent = label;
      if (!panel.hidden) check();
    },
    clear() {
      close(false);
      active = null;
      history = [];
      question.value = '';
      log.replaceChildren();
      controls();
    }
  };
})();
