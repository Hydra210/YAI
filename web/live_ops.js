(() => {
  'use strict';
  const $ = (selector, root = document) => root.querySelector(selector);
  const fmt = (n) => Number.isFinite(Number(n)) ? new Intl.NumberFormat().format(Number(n)) : '—';
  const ago = (seconds) => seconds == null ? 'never used' : seconds < 2 ? 'just now' : seconds < 60 ? Math.round(seconds) + 's ago' : Math.floor(seconds / 60) + 'm ago';
  const pct = (remaining, limit) => Number.isFinite(Number(remaining)) && Number(limit) > 0
    ? Math.max(0, Math.min(100, Number(remaining) / Number(limit) * 100)) : null;
  let active = false, timer = null, lastData = null, loading = false;
  const nav = document.createElement('button');
  nav.type = 'button';
  nav.className = 'nav-item live-ops-nav';
  nav.innerHTML = '<span class="live-ops-nav-mark" aria-hidden="true"></span><span>live ops</span><span class="live-ops-live-dot" aria-hidden="true"></span>';
  async function getData() {
    const response = await fetch('/dashboard/api/live-ops', { credentials: 'same-origin', cache: 'no-store' });
    if (response.status === 403 || response.status === 401) return null;
    if (!response.ok) throw new Error('Live telemetry is temporarily unavailable.');
    return response.json();
  }
  function node(tag, cls, value) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (value !== undefined && value !== null) n.textContent = String(value);
    return n;
  }
  function rollingValue(value, previous, className) {
    const currentText = String(value == null ? '—' : value);
    const previousText = previous == null ? currentText : String(previous);
    const wrap = node('span', 'ops-counter' + (className ? ' ' + className : ''));
    wrap.setAttribute('aria-label', currentText);
    if (previousText === currentText || window.matchMedia('(prefers-reduced-motion: reduce)').matches || !Element.prototype.animate) {
      wrap.textContent = currentText;
      return wrap;
    }
    const oldChars = Array.from(previousText);
    const newChars = Array.from(currentText);
    const width = Math.max(oldChars.length, newChars.length);
    const oldPadded = oldChars.join('').padStart(width, ' ');
    const newPadded = newChars.join('').padStart(width, ' ');
    for (let i = 0; i < width; i += 1) {
      const oldChar = oldPadded[i], newChar = newPadded[i];
      const oldDigit = oldChar >= '0' && oldChar <= '9';
      const newDigit = newChar >= '0' && newChar <= '9';
      if (oldChar === newChar || (!oldDigit && !newDigit)) {
        const fixed = node('span', 'ops-counter-char', newChar === ' ' ? '' : newChar);
        if (newChar === ' ') fixed.classList.add('is-empty');
        wrap.append(fixed);
        continue;
      }
      const slot = node('span', 'ops-digit-window');
      const outgoing = node('span', 'ops-digit-old', oldChar === ' ' ? '' : oldChar);
      const incoming = node('span', 'ops-digit-new', newChar === ' ' ? '' : newChar);
      if (oldChar === ' ') outgoing.classList.add('is-empty');
      if (newChar === ' ') incoming.classList.add('is-empty');
      slot.append(outgoing, incoming);
      wrap.append(slot);
      const oldNumber = oldDigit ? Number(oldChar) : 0;
      const newNumber = newDigit ? Number(newChar) : 0;
      const direction = newNumber >= oldNumber ? -1 : 1;
      const easing = 'cubic-bezier(.2,.75,.25,1)';
      outgoing.animate(
        [{ transform: 'translateY(0%)', opacity: 1, filter: 'blur(0)' },
         { transform: 'translateY(' + (-direction * 115) + '%)', opacity: 0, filter: 'blur(2px)' }],
        { duration: 560, easing, fill: 'forwards', delay: i * 22 }
      );
      const animation = incoming.animate(
        [{ transform: 'translateY(' + (direction * 115) + '%)', opacity: 0, filter: 'blur(2px)' },
         { transform: 'translateY(0%)', opacity: 1, filter: 'blur(0)' }],
        { duration: 620, easing, fill: 'forwards', delay: i * 22 }
      );
      animation.onfinish = () => {
        if (!slot.isConnected) return;
        slot.replaceChildren(node('span', 'ops-counter-char', newChar));
        slot.className = 'ops-counter-char';
      };
    }
    return wrap;
  }
  function metric(label, value, detail, previousValue) {
    const card = node('div', 'ops-metric');
    card.append(node('span', 'ops-metric-label', label), rollingValue(value, previousValue, 'ops-metric-value'), node('span', 'ops-metric-detail', detail || ''));
    return card;
  }
  function quota(label, remaining, limit, suffix) {
    const wrap = node('div', 'ops-quota');
    const head = node('div', 'ops-quota-head');
    head.append(node('span', '', label), node('strong', '', remaining == null || limit == null ? 'waiting for provider data' : fmt(remaining) + ' / ' + fmt(limit) + (suffix || '')));
    wrap.append(head);
    const track = node('div', 'ops-quota-track');
    const fill = node('span', 'ops-quota-fill');
    const p = pct(remaining, limit);
    const widthClass = p === null ? 0 : Math.round(p / 5) * 5;
    fill.classList.add('w-' + widthClass);
    if (p !== null && p < 15) fill.classList.add('low');
    track.append(fill); wrap.append(track);
    return wrap;
  }
  function render(data, previousData = null) {
    const host = $('#workspace-content');
    if (!host) return;
    host.replaceChildren();
    const page = node('div', 'content-wrap ops-page' + (previousData ? '' : ' ops-first-render'));
    const crumb = node('div', 'breadcrumb');
    crumb.append(node('span', '', 'dashboard'), node('span', 'slash', '/'), node('span', 'current', 'live operations'));
    page.append(crumb);
    const heading = node('div', 'ops-heading');
    const title = node('div');
    title.append(node('div', 'ops-eyebrow', 'YUKI / SYSTEM MONITOR'), node('h1', '', 'Live operations'), node('p', '', 'A real-time view of the runtime. Read-only telemetry — no extra model calls.'));
    const live = node('div', 'ops-live-pill');
    live.append(node('span', 'ops-live-indicator'), node('span', '', 'LIVE'));
    heading.append(title, live); page.append(heading);
    const pools = Array.isArray(data.pools) ? data.pools : [];
    const activeCount = Number(data.active_requests || 0);
    const metrics = node('div', 'ops-metrics');
    const combinedDetail = fmt(data.combined_tpm_limit) + ' TPM across ' + fmt(data.known_accounts) +
      ' healthy organizations' + (data.combined_tpm_estimated ? ' · includes estimates' : '');
    const previousOrchestration = previousData && previousData.orchestration;
    const orchestrationValue = data.orchestration && data.orchestration.enabled
      ? fmt(data.orchestration.healthy_coordinators) + ' / ' + fmt(data.orchestration.coordinator_accounts) : 'OFF';
    const previousOrchestrationValue = previousOrchestration && previousOrchestration.enabled
      ? fmt(previousOrchestration.healthy_coordinators) + ' / ' + fmt(previousOrchestration.coordinator_accounts) : 'OFF';
    metrics.append(
      metric('HEALTHY ORGS', fmt(data.known_accounts), fmt(data.usage_accounts) + ' configured organizations tracked', previousData ? fmt(previousData.known_accounts) : null),
      metric('COMBINED TPM LEFT', fmt(data.combined_tpm_remaining), combinedDetail, previousData ? fmt(previousData.combined_tpm_remaining) : null),
      metric('COMBINED TPM USED', fmt(data.combined_tpm_used), 'Estimated usage in the current minute window', previousData ? fmt(previousData.combined_tpm_used) : null),
      metric('ACTIVE INFERENCES', fmt(activeCount), activeCount ? 'Requests currently in flight' : 'No requests running right now', previousData ? fmt(previousData.active_requests || 0) : null),
      metric('TOTAL REQUESTS', fmt(data.total_requests), 'Across every configured organization', previousData ? fmt(previousData.total_requests) : null),
      metric('TOKENS USED', fmt(data.total_tokens), 'Actual usage across every configured organization', previousData ? fmt(previousData.total_tokens) : null),
      metric('ORCHESTRATOR', orchestrationValue, data.orchestration
        ? fmt(data.orchestration.healthy_workers) + ' / ' + fmt(data.orchestration.worker_accounts) + ' healthy worker organizations'
        : 'Coordinator pool status unavailable', previousData ? previousOrchestrationValue : null)
    );
    page.append(metrics);
    const sectionHead = node('div', 'ops-section-head');
    sectionHead.append(node('div', '', 'ACCOUNT NETWORK'), node('span', 'ops-section-meta', pools.length + ' saved-key cards visible · refreshes every 3 seconds'));
    page.append(sectionHead);
    const grid = node('div', 'ops-key-grid');
    if (!pools.length) grid.append(node('div', 'ops-empty', 'No Groq accounts are configured in this runtime.'));
    const previousPools = new Map((previousData && Array.isArray(previousData.pools) ? previousData.pools : [])
      .map((pool) => [String(pool.id || pool.label || ''), pool]));
    pools.forEach((pool) => {
      const previousPool = previousPools.get(String(pool.id || pool.label || ''));
      const busy = Number(pool.in_flight || 0) > 0;
      const card = node('article', 'ops-key-card' + (busy ? ' is-active' : ''));
      const top = node('div', 'ops-key-top');
      const identity = node('div', 'ops-key-identity');
      identity.append(node('span', 'ops-key-icon', 'G'), node('div', 'ops-key-title'));
      $('.ops-key-title', identity).append(node('strong', '', pool.label || 'Groq account'), node('span', 'ops-key-model', pool.model || 'No model request yet'));
      const status = node('span', 'ops-status ' + (busy ? 'busy' : pool.last_seen_seconds == null ? 'idle' : pool.status === 'error' ? 'error' : 'ready'), busy ? 'IN USE' : pool.last_seen_seconds == null ? 'STANDBY' : pool.status === 'error' ? 'LAST ERROR' : 'READY');
      top.append(identity, status); card.append(top);
      const mini = node('div', 'ops-key-stats');
      mini.append(node('div', '', fmt(pool.in_flight) + ' <small>in flight</small>'), node('div', '', fmt(pool.requests) + ' <small>requests</small>'), node('div', '', fmt(pool.tokens) + ' <small>tokens</small>'));
     
      mini.replaceChildren();
      [['in flight', pool.in_flight], ['requests', pool.requests], ['tokens', pool.tokens]].forEach(([label, value]) => {
        const item = node('div', 'ops-key-stat');
        const previousKey = label === 'in flight' ? 'in_flight' : label;
        item.append(rollingValue(fmt(value), previousPool ? fmt(previousPool[previousKey]) : null, ''), node('span', '', label)); mini.append(item);
      });
      card.append(mini);
      card.append(quota('TOKENS / MINUTE REMAINING', pool.tpm_remaining, pool.tpm_limit));
      card.append(quota('DAILY API REQUESTS REMAINING', pool.rpd_remaining, pool.rpd_limit));
      card.append(node('div', 'ops-key-foot', 'Last activity · ' + ago(pool.last_seen_seconds)));
      grid.append(card);
    });
    page.append(grid);
    const feedHead = node('div', 'ops-section-head ops-feed-head');
    feedHead.append(node('div', '', 'INFERENCE ACTIVITY'), node('span', 'ops-section-meta', 'Latest provider events'));
    page.append(feedHead);
    const feed = node('div', 'ops-feed');
    const events = Array.isArray(data.events) ? data.events : [];
    if (!events.length) feed.append(node('div', 'ops-empty', 'Waiting for the first request. When Yuki calls Groq, the selected account and result will appear here.'));
    events.slice(0, 30).forEach((event) => {
      const row = node('div', 'ops-event');
      const dot = node('span', 'ops-event-dot ' + (event.status === 'success' ? 'ok' : 'bad'));
      const details = node('div', 'ops-event-main');
      details.append(node('strong', '', event.key || 'Groq account'), node('span', '', event.model || 'Unknown model'));
      const result = node('div', 'ops-event-result');
      result.append(node('strong', '', event.status === 'success' ? 'COMPLETED' : String(event.status || 'EVENT').toUpperCase()), node('span', '', event.tokens == null ? 'usage unavailable' : fmt(event.tokens) + ' tokens'));
      const time = node('time', 'ops-event-time', new Date(Number(event.at || 0) * 1000).toLocaleTimeString());
      row.append(dot, details, result, time); feed.append(row);
    });
    page.append(feed);
    const note = node('p', 'ops-privacy-note', 'Privacy: this page never displays API keys, prompts, message contents, or private model reasoning. It only shows runtime activity, provider quota snapshots, model names, and token counts.');
    page.append(note);
    host.append(page);
  }
  async function refresh() {
    if (loading || !active) return;
    loading = true;
    try {
      const data = await getData();
      if (!data) {
        stop();
        nav.remove();
        return;
      }
      const previousData = lastData;
      lastData = data;
      render(data, previousData);
      nav.classList.add('ready');
    } catch (error) {
      const host = $('#workspace-content');
      if (active && host) {
        host.replaceChildren(node('div', 'content-wrap', 'Live telemetry is temporarily unavailable. It will retry automatically.'));
      }
    } finally { loading = false; }
  }
  function stop() {
    active = false;
    if (timer) clearInterval(timer);
    timer = null;
    nav.classList.remove('active');
  }
  function start() {
    active = true;
    nav.classList.add('active');
    document.querySelectorAll('.nav-item[aria-current="page"]').forEach((item) => item.removeAttribute('aria-current'));
    nav.setAttribute('aria-current', 'page');
    refresh();
    if (timer) clearInterval(timer);
    timer = setInterval(refresh, 3000);
  }
  nav.addEventListener('click', start);
  document.addEventListener('click', (event) => {
    if (event.target !== nav && !nav.contains(event.target) && event.target.closest && event.target.closest('.nav-item')) stop();
  }, true);
  async function install() {
    try {
      const data = await getData();
      if (!data) return;
      const sectionNav = $('#section-nav');
      const statsNav = $('#statistics-nav');
      if (!sectionNav || !statsNav || nav.isConnected) return;
      statsNav.insertAdjacentElement('afterend', nav);
      nav.classList.add('ready');
      if (active) render(data);
    } catch (_) {  }
  }
  install();
  const observer = new MutationObserver(() => {
    if (!nav.isConnected) install();
    if (active && $('#workspace-content') && !$('.ops-page')) render(lastData || { pools: [], events: [] });
  });
  observer.observe(document.body, { childList: true, subtree: true });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      if (timer) clearInterval(timer);
      timer = null;
    } else if (active) {
      refresh();
      timer = setInterval(refresh, 3000);
    }
  });
})();
