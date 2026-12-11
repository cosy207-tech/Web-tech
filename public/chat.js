(() => {
  const $ = id => document.getElementById(id);
  const toggle = $('aiChatToggle'), panel = $('aiChatPanel'), close = $('aiChatClose');
  const form = $('aiChatForm'), input = $('aiChatInput'), messages = $('aiChatMessages');
  if (!toggle || !panel || !form) return;
  const show = on => { panel.hidden = !on; toggle.setAttribute('aria-expanded', String(on)); if (on) input.focus(); };
  toggle.addEventListener('click', () => show(panel.hidden));
  close.addEventListener('click', () => show(false));
  const add = (text, who) => { const p = document.createElement('p'); p.className = `ai-msg ${who}`; p.textContent = text; messages.appendChild(p); messages.scrollTop = messages.scrollHeight; return p; };
  form.addEventListener('submit', async e => {
    e.preventDefault(); const message = input.value.trim(); if (!message) return;
    add(message, 'user'); input.value = ''; input.disabled = true;
    const waiting = add('TechShop đang tìm sản phẩm phù hợp...', 'bot');
    try {
      const response = await fetch('/api/assistant/chat', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-TechShop': '1' }, body: JSON.stringify({ message })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Không thể gửi câu hỏi.');
      waiting.textContent = data.answer || 'Chưa có câu trả lời.';
    } catch (err) { waiting.textContent = err.message || 'Không kết nối được máy chủ.'; }
    finally { input.disabled = false; input.focus(); messages.scrollTop = messages.scrollHeight; }
  });
})();
