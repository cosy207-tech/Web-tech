(() => {
  const panel = document.getElementById('ts-ai-panel');
  const launch = document.getElementById('ts-ai-launch');
  const close = document.getElementById('ts-ai-close');
  const form = document.getElementById('ts-ai-form');
  const input = document.getElementById('ts-ai-input');
  const send = document.getElementById('ts-ai-send');
  const messages = document.getElementById('ts-ai-messages');
  if (!panel || !launch || !form) return;

  const history = [];
  let conversationState = {};
  let pending = null;
  let quickActions = null;
  const customer = () => typeof session !== 'undefined' ? session?.id ?? session?.name ?? null : null;
  let owner = customer();
  const roles = {cpu: 'CPU', motherboard: 'Mainboard', gpu: 'GPU', ram: 'RAM', storage: 'Ổ lưu trữ',
    psu: 'Nguồn', case: 'Vỏ case', cooler: 'Tản nhiệt CPU', monitor: 'Màn hình',
    keyboard: 'Bàn phím', mouse: 'Chuột'};
  const fields = {spec: 'Thông số nổi bật', brand: 'Hãng', model: 'Model', socket: 'Socket',
    memory_type: 'Chuẩn RAM', form_factor: 'Kích thước', supported_form_factors: 'Kích thước hỗ trợ',
    capacity_gb: 'Dung lượng (GB)', ram_gb: 'RAM (GB)', gpu_memory_gb: 'VRAM (GB)', cores: 'Số nhân',
    threads: 'Số luồng', interface: 'Giao tiếp', cpu_model: 'CPU', gpu_model: 'GPU', use_case: 'Nhu cầu',
    wattage: 'Công suất (W)', tdp_watts: 'TDP (W)', recommended_psu_watts: 'Nguồn khuyến nghị (W)',
    warranty_months: 'Bảo hành (tháng)', chipset: 'Chipset'};
  const price = new Intl.NumberFormat('vi-VN', {style: 'currency', currency: 'VND'});
  const encoder = new TextEncoder();

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function add(text, role, extra = '') {
    const node = element('div', `ts-ai-msg ${role} ${extra}`, text);
    messages.append(node);
    messages.scrollTop = messages.scrollHeight;
    return node;
  }

  async function showProduct(id) {
    if (typeof openDetail !== 'function' || typeof loadProducts !== 'function') return;
    try {
      if (!prods.some(product => product.id === id)) await loadProducts();
      if (!prods.some(product => product.id === id)) throw new Error();
      toggle(false);
      await openDetail(id);
    } catch {
      add('Không mở được sản phẩm. Sản phẩm có thể đã ngừng bán.', 'bot');
    }
  }

  function productLink(product) {
    if (!Number.isSafeInteger(product.id) || product.id < 1) return element('span');
    const expected = `/?assistant_product=${product.id}`;
    const link = element('a', 'ts-ai-detail', 'Xem chi tiết');
    link.href = product.detail_url === expected ? product.detail_url : expected;
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      void showProduct(product.id);
    });
    return link;
  }

  function productImage(product) {
    const frame = element('div', 'ts-ai-picture');
    const placeholder = element('span', '', 'Chưa có ảnh');
    frame.append(placeholder);
    const isCooler = product.role === 'cooler' || product.specs?.interface === 'CPU Cooler';
    const fallback = typeof productFallbackImage === 'function'
      ? productFallbackImage(product.category, product.name, product.specs) : '';
    const photo = typeof product.image_url === 'string' && /^\/media\/products\/[\w.% -]+$/u.test(product.image_url)
      ? product.image_url : '';
    if (!photo && !fallback) return frame;

    const image = element('img');
    image.loading = 'lazy';
    let illustrative = !photo;
    function loadPicture() {
      image.alt = illustrative ? roles[product.role] || (isCooler ? 'Tản nhiệt CPU' : product.category) : product.name;
      image.src = illustrative ? fallback : photo;
    }
    image.addEventListener('load', () => {
      placeholder.hidden = true;
      image.classList.add('loaded');
    });
    image.addEventListener('error', () => {
      if (!illustrative && fallback) {
        illustrative = true;
        loadPicture();
      } else {
        image.remove();
      }
    });
    frame.append(image);
    loadPicture();
    return frame;
  }

  const stock = product => product.stock > 0 ? `Còn ${product.stock} sản phẩm` : 'Hết hàng';

  function card(product) {
    const item = element('article', 'ts-ai-card');
    const info = element('div', 'ts-ai-card-info');
    info.append(element('small', 'ts-ai-role', roles[product.role] || product.category),
      element('strong', '', product.name), element('b', 'ts-ai-price', price.format(product.price)),
      element('span', 'ts-ai-stock', stock(product)));
    const specs = product.spec || Object.entries(product.specs || {}).slice(0, 4)
      .map(([name, value]) => `${fields[name] || name} ${value}`).join(' · ');
    if (specs) info.append(element('small', 'ts-ai-spec', specs));
    info.append(productLink(product));
    item.append(productImage(product), info);
    return item;
  }

  function renderBuild(build) {
    const section = element('section', 'ts-ai-results');
    section.append(element('h3', '', 'Cấu hình PC'), ...build.components.map(card));
    const summary = element('dl', 'ts-ai-summary');
    const line = (name, value) => summary.append(element('dt', '', name), element('dd', '', value));
    const partial = build.missing_roles.length || build.unavailable_roles.length;
    if (build.peripheral_total > 0) {
      line('Bộ máy', price.format(build.pc_total));
      line('Thiết bị ngoại vi', price.format(build.peripheral_total));
    }
    line(partial ? 'Tạm tính thiết bị hiện có' : 'Tổng cấu hình', price.format(build.total_price));
    if (build.budget != null) {
      line('Ngân sách', price.format(build.budget));
      line(build.remaining_budget < 0 ? 'Vượt ngân sách' : 'Còn lại', price.format(Math.abs(build.remaining_budget)));
    }
    const status = {compatible: 'Đạt các kiểm tra của PC Builder', incompatible: 'Có linh kiện không tương thích',
      insufficient_data: 'Chưa đủ dữ liệu để kết luận'};
    line('Tương thích', status[build.compatibility]);
    if (build.psu_wattage && build.recommended_psu_watts) {
      line('Nguồn', `${build.psu_wattage} W · mức cần ${build.recommended_psu_watts} W`);
      if (build.psu_headroom_watts >= 0) line('Công suất dự phòng', `${build.psu_headroom_watts} W`);
    }
    if (build.cpu_cooling) {
      const cooling = {bundled: 'Đi kèm CPU, đã tính trong giá CPU', separate: 'Tản rời đã có trong cấu hình',
        unconfirmed: 'Chưa xác nhận có tản nhiệt'};
      line('Tản nhiệt CPU', cooling[build.cpu_cooling]);
    }
    section.append(summary);
    const alerts = [...build.errors, ...build.warnings];
    if (build.missing_roles.length) alerts.unshift(`Còn thiếu ${build.missing_roles.map(role => roles[role]).join(', ')}.`);
    if (alerts.length) {
      const list = element('ul', 'ts-ai-warnings');
      for (const warning of alerts) list.append(element('li', '', warning));
      section.append(list);
    }
    return section;
  }

  function renderComparison(comparison) {
    const section = element('section', 'ts-ai-results');
    section.append(element('h3', '', 'So sánh sản phẩm'));
    if (comparison.unavailable_ids.length) {
      section.append(element('p', '', 'Một số sản phẩm được yêu cầu đã ngừng bán.'));
    }
    if (comparison.products.length < 2) {
      section.append(element('p', '', 'Cần ít nhất hai sản phẩm đang bán để so sánh.'), ...comparison.products.map(card));
      return section;
    }
    const scroller = element('div', 'ts-ai-table-scroll');
    scroller.tabIndex = 0;
    scroller.setAttribute('aria-label', 'Bảng so sánh có thể cuộn ngang');
    const table = element('table', 'ts-ai-table');
    const head = table.createTHead().insertRow();
    head.append(element('th', '', 'Tiêu chí'));
    for (const product of comparison.products) {
      const cell = element('th');
      cell.scope = 'col';
      cell.append(productImage(product), element('strong', '', product.name), productLink(product));
      head.append(cell);
    }
    const body = table.createTBody();
    const row = (label, values) => {
      const tr = body.insertRow();
      const title = element('th', '', label);
      title.scope = 'row';
      tr.append(title, ...values.map(value => element('td', '', value ?? 'Chưa có dữ liệu')));
    };
    row('Giá bán', comparison.products.map(product => price.format(product.price)));
    row('Tồn kho', comparison.products.map(stock));
    for (const spec of comparison.rows) row(fields[spec.field] || spec.field, spec.values);
    scroller.append(table);
    section.append(scroller);
    return section;
  }

  function renderResults(data) {
    if (data.build_summary) return renderBuild(data.build_summary);
    if (data.comparison) return renderComparison(data.comparison);
    if (!data.products?.length) return null;
    const section = element('section', 'ts-ai-results');
    section.append(...data.products.map(card));
    return section;
  }

  function requestBody(message) {
    const context = history.slice();
    let json = JSON.stringify({message, history: context, conversation_state: conversationState});
    while (context.length && encoder.encode(json).length > 15 * 1024) {
      context.splice(0, 2);
      json = JSON.stringify({message, history: context, conversation_state: conversationState});
    }
    return json;
  }

  function toggle(open) {
    panel.classList.toggle('open', open);
    launch.setAttribute('aria-expanded', String(open));
    (open ? input : launch).focus();
  }

  function resetConversation() {
    pending?.abort();
    pending = null;
    owner = customer();
    send.disabled = false;
    input.value = '';
    history.length = 0;
    conversationState = {};
    quickActions = null;
    messages.replaceChildren();
    add('Bạn muốn tìm linh kiện, so sánh sản phẩm hay lắp một bộ PC? Cho mình biết nhu cầu và ngân sách dự kiến nhé.', 'bot');
  }

  const actions = element('div', 'ts-ai-actions');
  const reset = element('button', 'ts-ai-reset', 'Tư vấn mới');
  reset.type = 'button';
  close.before(actions);
  actions.append(reset, close);
  reset.addEventListener('click', () => { resetConversation(); input.focus(); });
  launch.addEventListener('click', () => {
    if (owner !== customer()) resetConversation();
    toggle(!panel.classList.contains('open'));
  });
  close.addEventListener('click', () => toggle(false));
  panel.addEventListener('keydown', event => { if (event.key === 'Escape') toggle(false); });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;
    if (owner !== customer()) resetConversation();
    if (pending) return;
    const request = new AbortController();
    pending = request;
    add(message, 'user');
    input.value = '';
    send.disabled = true;
    const waiting = add('TechShop AI đang tra cứu…', 'bot', 'wait');
    try {
      const response = await fetch('/api/assistant/chat', {
        method: 'POST', credentials: 'same-origin', signal: request.signal,
        headers: {'Content-Type': 'application/json', 'X-TechShop': '1'},
        body: requestBody(message),
      });
      const data = await response.json();
      if (request !== pending) return;
      if (owner !== customer()) { resetConversation(); return; }
      if (!response.ok) throw new Error(data.error || 'Không thể kết nối AI.');
      waiting.remove();
      const answer = add(data.answer, 'bot');
      const results = renderResults(data);
      if (results) {
        messages.append(results);
        answer.scrollIntoView({block: 'start'});
      }
      conversationState = data.conversation_state || conversationState;
      quickActions?.remove();
      quickActions = null;
      if (Array.isArray(data.quick_actions) && data.quick_actions.length) {
        quickActions = element('div', 'ts-ai-quick-actions');
        for (const label of data.quick_actions) {
          const button = element('button', '', label);
          button.type = 'button';
          button.addEventListener('click', () => {
            if (pending) return;
            input.value = label;
            form.requestSubmit();
          });
          quickActions.append(button);
        }
        messages.append(quickActions);
        messages.scrollTop = messages.scrollHeight;
      }
      history.push({role: 'user', text: message}, {role: 'model', text: data.answer.slice(0, 1000)});
      if (history.length > 6) history.splice(0, history.length - 6);
    } catch (error) {
      if (request === pending && owner === customer()) add(error.message, 'bot');
    } finally {
      waiting.remove();
      if (request === pending) {
        pending = null;
        send.disabled = false;
        if (panel.classList.contains('open')) input.focus();
      }
    }
  });

  const linkedProduct = new URLSearchParams(location.search).get('assistant_product');
  if (linkedProduct && /^\d{1,16}$/.test(linkedProduct) && Number.isSafeInteger(Number(linkedProduct))) {
    const storefront = document.getElementById('vShop');
    if (storefront) {
      const openLinkedProduct = () => {
        if (!storefront.hidden && typeof prods !== 'undefined' && prods.length) {
          observer.disconnect();
          void showProduct(Number(linkedProduct));
        }
      };
      const observer = new MutationObserver(openLinkedProduct);
      observer.observe(storefront, {childList: true, subtree: true});
      openLinkedProduct();
      window.setTimeout(() => observer.disconnect(), 15000);
    }
  }
  resetConversation();
})();
