// framework-orchestrator recorder: injected into every page of the recording browser.
// Reports trusted user actions (click, fill, select, check, press Enter) with locator candidates
// and how many elements each candidate matches on the live page. Secrets are masked here, before
// anything leaves the page. Top frame only: locators inside iframes need a frame switch.
(() => {
  if (window.top !== window || window.__foRecorderInstalled) return;
  window.__foRecorderInstalled = true;

  const BINDING = '__foRecord';
  const MAX_TEXT = 80;
  const SECRET_AUTOCOMPLETE = /cc-|one-time-code|current-password|new-password/i;
  const TEXT_TYPES = new Set(['text', 'email', 'tel', 'url', 'password', 'search', 'number', 'date',
    'datetime-local', 'month', 'time', 'week', '']);
  const INPUT_ROLES = { button: 'button', submit: 'button', reset: 'button', image: 'button',
    checkbox: 'checkbox', radio: 'radio', range: 'slider', number: 'spinbutton',
    search: 'searchbox', text: 'textbox', email: 'textbox', tel: 'textbox', url: 'textbox' };
  const CLICKABLE = 'a,button,input,select,textarea,summary,label,[role=button],[role=link],' +
    '[role=menuitem],[role=tab],[role=checkbox],[role=radio],[role=option],[role=switch],[onclick]';
  const TEST_ATTRS = ['data-test', 'data-qa', 'data-cy', 'data-test-id'];
  const lastFill = new WeakMap();

  const clip = (s) => {
    if (s == null) return null;
    const t = String(s).replace(/\s+/g, ' ').trim();
    return t ? t.slice(0, MAX_TEXT) : null;
  };
  const quoteAttr = (v) => '"' + v.replace(/["\\]/g, '\\$&') + '"';
  const attrSel = (name, v) => `[${name}=${quoteAttr(v)}]`;
  const count = (sel) => { try { return document.querySelectorAll(sel).length; } catch (_) { return 0; } };
  const countXPath = (xp) => {
    try {
      return document.evaluate(xp, document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null)
        .snapshotLength;
    } catch (_) { return 0; }
  };
  const inputType = (el) => (el.getAttribute('type') || 'text').toLowerCase();
  const isTextInput = (el) => (el.tagName === 'INPUT' && TEXT_TYPES.has(inputType(el))) ||
    el.tagName === 'TEXTAREA';

  function roleOf(el) {
    const explicit = clip(el.getAttribute('role'));
    if (explicit) return explicit.split(' ')[0];
    const tag = el.tagName.toLowerCase();
    if (tag === 'a') return el.hasAttribute('href') ? 'link' : null;
    if (tag === 'button') return 'button';
    if (tag === 'select') return el.multiple || el.size > 1 ? 'listbox' : 'combobox';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') return INPUT_ROLES[inputType(el)] || null;
    return null;
  }

  function labelText(el) {
    const ids = el.getAttribute('aria-labelledby');
    if (ids) {
      const text = ids.split(/\s+/).map((id) => document.getElementById(id))
        .filter(Boolean).map((n) => n.innerText).join(' ');
      if (clip(text)) return clip(text);
    }
    if (el.labels && el.labels.length) return clip(el.labels[0].innerText);
    return clip(el.getAttribute('aria-label'));
  }

  function ownText(el) {
    if (el.tagName === 'INPUT') {
      return ['button', 'submit', 'reset'].includes(inputType(el)) ? clip(el.value) : null;
    }
    if (['SELECT', 'TEXTAREA'].includes(el.tagName)) return null;
    return clip(el.innerText);
  }

  function accessibleName(el) {
    return labelText(el) || ownText(el) || clip(el.getAttribute('alt')) ||
      clip(el.getAttribute('title')) || clip(el.getAttribute('placeholder'));
  }

  // Playwright matches role names, labels, placeholders and text as case-insensitive substrings.
  const contains = (have, want) => !!have && have.toLowerCase().includes(want.toLowerCase());
  const scan = (pred) => {
    let n = 0;
    for (const e of document.querySelectorAll('a,button,input,select,textarea,summary,[role]')) {
      if (pred(e)) n += 1;
    }
    return n;
  };
  const countText = (text) => {
    let n = 0;
    for (const e of document.body ? document.body.querySelectorAll('*') : []) {
      const direct = Array.from(e.childNodes).filter((c) => c.nodeType === Node.TEXT_NODE)
        .map((c) => c.textContent).join(' ');
      if (contains(clip(direct), text)) n += 1;
    }
    return n;
  };

  function cssCandidates(el, tag) {
    const out = [];
    for (const attr of TEST_ATTRS) {
      const v = el.getAttribute(attr);
      if (v) out.push(tag + attrSel(attr, v));
    }
    const aria = el.getAttribute('aria-label');
    if (aria) out.push(tag + attrSel('aria-label', aria));
    const type = el.getAttribute('type');
    const anchor = el.parentElement && el.parentElement.closest('[id]');
    if (anchor) {
      out.push(`#${CSS.escape(anchor.id)} ${tag}${type ? attrSel('type', type) : ''}`);
    }
    const classes = Array.from(el.classList).filter((c) => /^[A-Za-z][\w-]*$/.test(c)).slice(0, 2);
    if (classes.length) out.push(tag + classes.map((c) => '.' + CSS.escape(c)).join(''));
    return out;
  }

  function xpathCandidates(el, tag, text) {
    const out = [];
    if (text && !text.includes("'")) out.push(`//${tag}[normalize-space()='${text}']`);
    const ph = el.getAttribute('placeholder');
    if (ph && !ph.includes("'")) out.push(`//${tag}[@placeholder='${ph}']`);
    return out;
  }

  function candidates(el) {
    const tag = el.tagName.toLowerCase();
    const out = [];
    const add = (strategy, value, n, accessible_name) => {
      if (value) out.push({ strategy, value, count: n, accessible_name: accessible_name || null });
    };
    if (el.id) add('id', el.id, count('#' + CSS.escape(el.id)));
    const testid = el.getAttribute('data-testid');
    if (testid) add('testid', testid, count(attrSel('data-testid', testid)));
    const name = el.getAttribute('name');
    if (name) add('name', name, count(attrSel('name', name)));
    const role = roleOf(el);
    const accName = accessibleName(el);
    if (role && accName) {
      add('role', role, scan((e) => roleOf(e) === role && contains(accessibleName(e), accName)),
        accName);
    }
    const label = labelText(el);
    if (label) add('label', label, scan((e) => contains(labelText(e), label)));
    const ph = el.getAttribute('placeholder');
    if (ph) add('placeholder', ph, scan((e) => contains(e.getAttribute('placeholder'), ph)));
    const own = ownText(el);
    const text = own && own.length <= 50 && tag !== 'input' ? own : null; // short = not clipped
    if (text) add('text', text, countText(text));
    for (const sel of cssCandidates(el, tag)) add('css', sel, count(sel));
    for (const xp of xpathCandidates(el, tag, text)) {
      add('xpath', xp, countXPath(xp));
    }
    return out;
  }

  function describe(el) {
    return {
      tag: el.tagName.toLowerCase(),
      type: el.tagName === 'INPUT' ? inputType(el) : null,
      role: roleOf(el),
      label: accessibleName(el),
      id: clip(el.id),
      name: clip(el.getAttribute('name')),
      testid: clip(el.getAttribute('data-testid')),
      placeholder: clip(el.getAttribute('placeholder')),
      candidates: candidates(el).slice(0, 20),
    };
  }

  function isSecret(el) {
    return (el.tagName === 'INPUT' && inputType(el) === 'password') ||
      SECRET_AUTOCOMPLETE.test(el.getAttribute('autocomplete') || '');
  }

  function send(action, el, value) {
    try {
      const report = window[BINDING];
      if (typeof report !== 'function') return;
      report({ action, value, url: location.href, title: clip(document.title) || '',
        element: describe(el) });
    } catch (_) { /* never break the page under test */ }
  }

  function sendFill(el) {
    const value = isSecret(el) ? '<masked>' : el.value;
    if (lastFill.get(el) === el.value) return;
    lastFill.set(el, el.value);
    send('fill', el, value);
  }

  document.addEventListener('click', (e) => {
    if (!e.isTrusted || !(e.target instanceof Element)) return;
    const el = e.target.closest(CLICKABLE) || e.target;
    if (el.tagName === 'LABEL' && el.control) return; // the control reports its own change
    if (['SELECT', 'TEXTAREA', 'OPTION'].includes(el.tagName)) return;
    if (el.tagName === 'INPUT' && !['button', 'submit', 'reset', 'image'].includes(inputType(el))) {
      return; // focus clicks; fill / check are reported on change
    }
    send('click', el, null);
  }, true);

  document.addEventListener('change', (e) => {
    const el = e.target;
    if (!e.isTrusted || !(el instanceof Element)) return;
    if (el.tagName === 'SELECT') {
      const option = el.selectedOptions && el.selectedOptions[0];
      send('select', el, option ? clip(option.label || option.text) : null);
    } else if (el.tagName === 'INPUT' && ['checkbox', 'radio'].includes(inputType(el))) {
      send(el.checked ? 'check' : 'uncheck', el, null);
    } else if (isTextInput(el)) {
      sendFill(el);
    }
  }, true);

  document.addEventListener('keydown', (e) => {
    const el = e.target;
    if (!e.isTrusted || e.key !== 'Enter' || !(el instanceof Element) || !isTextInput(el)) return;
    if (el.tagName === 'TEXTAREA') return;
    sendFill(el);
    send('press', el, 'Enter');
  }, true);
})();
