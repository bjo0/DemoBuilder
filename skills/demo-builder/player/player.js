// DemoBuilder player. Everything on screen is a function of (pace, time); the clock is the audio
// element of the chosen pace, so seeking, speed changes and pace changes stay in sync by design.
(() => {
  const D = JSON.parse(document.getElementById('demo').textContent);
  const [W, H] = D.size;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const stage = $('#stage'), capEl = $('#cap'), capText = $('#cap span');
  stage.style.width = W + 'px';
  stage.style.height = H + 'px';
  stage.classList.add(H > W ? 'portrait' : 'landscape');
  if (D.accent) document.documentElement.style.setProperty('--accent', D.accent);

  const hash = new URLSearchParams(location.hash.slice(1));
  const still = hash.has('still');
  let pace = Math.max(0, D.paces.findIndex(p => p.name === hash.get('pace')));
  let speed = clampSpeed(parseFloat(hash.get('speed')) || 1);
  let t = parseFloat(hash.get('t')) || 0, playing = false, cur = -1, scale = 1;
  const at = a => (Array.isArray(a) ? a[pace] : a || 0);
  function clampSpeed(v) { return Math.min(3, Math.max(0.25, Math.round(v * 4) / 4)); }

  // ---------- scene builders: each sets o.update(localSeconds) ----------
  const win = (os, title, body, cls, url) =>
    `<div class="win ${os} ${cls}"><div class="tb"><span class="lights"><i></i><i></i><i></i></span>` +
    `<span class="tt">${esc(title)}</span><span class="url">${esc(url || title)}</span><span class="wbtns"><i>&#x2013;</i><i>&#x25A1;</i><i>&#x2715;</i></span></div>` +
    `<div class="wb">${body}</div></div>`;

  const builders = {
    slide(o) {
      const s = o.s, items = [];
      let h = '';
      const add = (cls, it, tag = 'div') => {
        if (it == null) return;
        const x = typeof it === 'string' ? { text: it } : it;
        items.push(x);
        h += `<${tag} class="it ${cls}">${x.html || esc(x.text) + (x.note ? `<small>${esc(x.note)}</small>` : '')}</${tag}>`;
      };
      add('kicker', s.kicker); add('title', s.title, 'h1'); add('subtitle', s.subtitle);
      if (s.bullets) { h += '<ul>'; s.bullets.forEach(b => add('bullet', b, 'li')); h += '</ul>'; }
      if (s.chips) { h += '<div class="chips">'; s.chips.forEach(c => add('chip', c, 'span')); h += '</div>'; }
      if (s.code) {
        const c = typeof s.code === 'string' ? { text: s.code } : s.code;
        add('code', { at: c.at, html: `<div class="code-h"><span>${esc(c.label || '')}</span>` +
          `<button class="copy">Copy</button></div><pre>${esc(c.text)}</pre>` });
      }
      add('foot', s.foot);
      o.el.innerHTML = `<div class="slide-in">${h}</div>`;
      const els = [...o.el.querySelectorAll('.it')];
      o.update = lt => els.forEach((e, i) => e.classList.toggle('on', lt >= at(items[i].at)));
    },

    terminal(o) {
      const s = o.s;
      o.el.innerHTML = win(s.os || 'mac', s.title || 'Terminal', '<pre class="term"></pre>', 'termwin');
      const pre = $('.term', o.el), P = `<span class="pr">${esc(s.prompt || '$ ')}</span>`;
      let prev = null;
      o.update = lt => {
        let h = '', typing = false;
        for (const st of s.steps) {
          const a = at(st.at);
          if (lt < a) break;
          if (st.clear) { h = ''; continue; }
          if (st.type != null) {
            const n = Math.min(st.type.length, Math.floor((lt - a) * st.cps));
            h += P + esc(st.type.slice(0, n));
            if (n < st.type.length) { typing = true; break; }
            h += '\n';
          }
          if (st.out != null) h += `<span class="${st.class || ''}">${esc(st.out)}</span>\n`;
        }
        h += (typing ? '' : P) + '<span class="caret"></span>';
        if (h !== prev) { pre.innerHTML = h; prev = h; pre.scrollTop = pre.scrollHeight; }
      };
    },

    app(o) {
      const s = o.s;
      const side = s.sidebar ? `<div class="side">${s.sidebar.map((x, i) =>
        `<div class="si${i === (s.active || 0) ? ' act' : ''}" id="side-${i}">${esc(x)}</div>`).join('')}</div>` : '';
      const tools = s.toolbar ? `<div class="tools">${s.toolbar.map((x, i) =>
        `<span class="db-btn" id="tool-${i}">${esc(x)}</span>`).join('')}</div>` : '';
      const html = win(s.os || 'mac', s.title || 'App',
        `${side}<div class="main">${tools}<div class="content">${s.html || ''}</div></div>`, 'appwin', s.url) + '<div class="ptr"></div>';
      let done, typers, last = -1;
      const q = sel => o.el.querySelector(sel);
      const list = v => (Array.isArray(v) ? v : [v]);
      const point = to => {
        const r = o.el.getBoundingClientRect();
        if (Array.isArray(to)) return [to[0] * r.width / scale, to[1] * r.height / scale];
        const e = q(to);
        if (!e) return null;
        const b = e.getBoundingClientRect();
        return [(b.left + b.width / 2 - r.left) / scale, (b.top + b.height / 2 - r.top) / scale];
      };
      const move = to => { const p = point(to); if (p) { q('.ptr').style.transform = `translate(${p[0]}px,${p[1]}px)`; } return p; };
      const init = () => { o.el.innerHTML = html; done = 0; typers = []; move(s.pointer || [0.8, 0.85]); };
      const apply = st => {
        if (st.os) { const w = q('.win'); w.classList.remove('mac', 'windows', 'browser'); w.classList.add(st.os); }
        if (st.title) q('.tt').textContent = st.title;
        if (st.cursor) move(st.cursor);
        if (st.click) {
          const p = move(st.click), e = q(st.click);
          if (p) { const r = document.createElement('div'); r.className = 'ripple'; r.style.left = p[0] + 'px'; r.style.top = p[1] + 'px';
            o.el.appendChild(r); r.addEventListener('animationend', () => r.remove()); }
          if (e) { e.classList.remove('clicked'); void e.offsetWidth; e.classList.add('clicked'); }
        }
        if (st.show) list(st.show).forEach(x => { const e = q(x); if (e) { e.classList.remove('db-hidden'); e.classList.add('db-fade'); } });
        if (st.hide) list(st.hide).forEach(x => q(x) && q(x).classList.add('db-hidden'));
        if (st.addClass) q(st.addClass[0]) && q(st.addClass[0]).classList.add(st.addClass[1]);
        if (st.removeClass) q(st.removeClass[0]) && q(st.removeClass[0]).classList.remove(st.removeClass[1]);
        if (st.set) q(st.set[0]) && (q(st.set[0]).innerHTML = st.set[1]);
        if (st.type) typers.push(st);
      };
      init();
      o.update = lt => {
        if (lt < last) init();
        last = lt;
        while (done < s.steps.length && at(s.steps[done].at) <= lt) apply(s.steps[done++]);
        for (const st of typers) {
          const e = q(st.type);
          if (!e) continue;
          const n = Math.min(st.text.length, Math.floor((lt - at(st.at)) * st.cps));
          if (e.textContent.length !== n || n === 0) e.textContent = st.text.slice(0, n);
          e.classList.toggle('typing', n < st.text.length);
        }
      };
    },

    screenshot(o) {
      const s = o.s, framed = s.frame && s.frame !== 'none', port = H > W;
      const availW = W - (port ? 24 : 120), availH = H - (port ? 230 : 160) - (framed ? 36 : 0);
      const k = Math.min(availW / s.iw, availH / s.ih), vw = Math.round(s.iw * k), vh = Math.round(s.ih * k);
      const inner = `<div class="shot${framed ? '' : ' shotbare'}" style="width:${vw}px;height:${vh}px">` +
        `<div class="shot-in"><img src="${s.src}" alt=""><div class="hl"><span class="hl-l"></span></div></div></div>`;
      o.el.innerHTML = framed ? win(s.frame, s.title || '', inner, 'shotwin', s.url) : inner;
      const inn = $('.shot-in', o.el), hl = $('.hl', o.el), lab = $('.hl-l', o.el);
      let prev = '';
      o.update = lt => {
        let z = null, h = null;
        for (const st of s.steps || []) {
          if (at(st.at) > lt) break;
          if (st.reset) { z = null; h = null; }
          if (st.zoom !== undefined) z = st.zoom || null;
          if (st.highlight !== undefined) h = st.highlight ? st : null;
        }
        const key = JSON.stringify([z, h && h.highlight, h && h.label]);
        if (key === prev) return;
        prev = key;
        let sc = 1, tx = 0, ty = 0;
        if (z) {
          sc = Math.min(5, Math.min(1 / z[2], 1 / z[3]) * 0.86);
          tx = Math.min(0, Math.max(vw * (1 - sc), (0.5 - (z[0] + z[2] / 2) * sc) * vw));
          ty = Math.min(0, Math.max(vh * (1 - sc), (0.5 - (z[1] + z[3] / 2) * sc) * vh));
        }
        inn.style.transform = `translate(${tx}px,${ty}px) scale(${sc})`;
        inn.style.setProperty('--k', 1 / sc);
        hl.classList.toggle('on', !!h);
        if (h) {
          const r = h.highlight;
          hl.style.left = r[0] * 100 + '%'; hl.style.top = r[1] * 100 + '%';
          hl.style.width = r[2] * 100 + '%'; hl.style.height = r[3] * 100 + '%';
          hl.classList.toggle('below', r[1] < 0.14);
          lab.textContent = h.label || '';
        }
      };
    },
  };

  const scenes = D.scenes.map(s => {
    const el = document.createElement('section');
    el.className = `scene ${s.type} ${s.class || ''}`;
    stage.insertBefore(el, capEl);
    const o = { s, el };
    builders[s.type](o);
    return o;
  });

  // ---------- audio: one track per native pace ----------
  const bytes = b64 => { const bin = atob(b64), u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i); return u8; };
  const auds = D.paces.map(p => {
    const a = new Audio();
    if (p.audio) {
      // Some viewers (in-app previews, sandboxed frames) refuse blob: media, so fall back to data:.
      let triedData = false;
      a.addEventListener('error', () => {
        if (triedData) return;
        triedData = true;
        a.src = `data:${p.mime};base64,${p.audio}`;
        a.load();
        if (playing && a === auds[pace]) startAudio();
      });
      try {
        a.src = URL.createObjectURL(new Blob([bytes(p.audio)], { type: p.mime }));
      } catch (_) { triedData = true; a.src = `data:${p.mime};base64,${p.audio}`; }
    }
    a.preload = 'auto';
    a.preservesPitch = true; a.webkitPreservesPitch = true; a.mozPreservesPitch = true;
    a.addEventListener('ended', () => { if (a === auds[pace] && mode === 'audio') { playing = false; t = total(); ui(); } });
    return a;
  });
  const total = () => D.paces[pace].total;
  const locate = time => { const st = D.paces[pace].starts; let i = st.length - 1; while (i > 0 && st[i] > time) i--; return i; };

  // ---------- render ----------
  const scrub = $('#scrub'), timeEl = $('#time');
  const mmss = x => `${Math.floor(x / 60)}:${String(Math.floor(x % 60)).padStart(2, '0')}`;
  function render() {
    t = Math.min(Math.max(t, 0), total());
    const i = locate(t), lt = t - D.paces[pace].starts[i];
    if (i !== cur) { scenes.forEach((o, j) => o.el.classList.toggle('live', j === i)); cur = i; }
    scenes[i].update(lt);
    const c = (D.scenes[i].caps[pace] || []).find(x => lt >= x[0] && lt < x[1]);
    const text = c ? c[2] : '';
    if (capText.textContent !== text) capText.textContent = text;
    lightWord(i, lt);
    if (!scrubbing) scrub.value = Math.round(t / total() * 1000);
    timeEl.textContent = `${mmss(t)} / ${mmss(total())}`;
  }
  // ---------- script panel ----------
  const panel = $('#script'), wordEls = [];
  D.scenes.forEach((s, i) => {
    if (!s.tokens || !s.tokens.length) { wordEls.push([]); return; }
    const p = document.createElement('p');
    p.innerHTML = s.tokens.map((w, j) => `<span class="w" data-s="${i}" data-w="${j}">${esc(w)}</span>`).join(' ');
    panel.appendChild(p);
    wordEls.push([...p.children]);
  });
  const flat = wordEls.flat(), offs = [];
  wordEls.reduce((n, a, i) => { offs[i] = n; return n + a.length; }, 0);
  let litAt = -2;
  function lightWord(i, lt) {
    const ws = D.scenes[i].words ? D.scenes[i].words[pace] : [];
    let j = -1;                                       // last word whose start has passed
    while (j + 1 < ws.length && ws[j + 1][0] <= lt) j++;
    const g = offs[i] + j, now = j >= 0 && lt < ws[j][1] + 0.25;
    const key = now ? g : -g - 3;
    if (key === litAt) return;
    litAt = key;
    flat.forEach((e, n) => { e.classList.toggle('said', n <= g); e.classList.toggle('now', now && n === g); });
    const e = flat[Math.max(g, 0)];
    if (e && panel.clientHeight && (e.offsetTop - panel.offsetTop < panel.scrollTop + 8 ||
        e.offsetTop - panel.offsetTop > panel.scrollTop + panel.clientHeight - 60))
      panel.scrollTop = e.offsetTop - panel.offsetTop - panel.clientHeight / 3;
  }
  panel.addEventListener('click', e => {
    const w = e.target.closest('.w');
    if (w) seek(D.paces[pace].starts[+w.dataset.s] + D.scenes[+w.dataset.s].words[pace][+w.dataset.w][0] + 0.01);
  });

  // The audio is the clock when it plays. Where a viewer will not play it, a timer takes over
  // so the demo still runs, silently, and a note says so.
  let mode = 'audio', lastTick = 0, waitTimer = 0;
  function startAudio() {
    const a = auds[pace];
    mode = 'wait';
    clearTimeout(waitTimer);
    waitTimer = setTimeout(() => { if (playing && mode === 'wait') setSilent(); }, 2000);
    try { a.currentTime = t; } catch (_) {}
    a.playbackRate = speed;
    let p;
    try { p = a.play(); } catch (_) { setSilent(); return; }
    const ok = () => { if (!playing) { a.pause(); return; }
      if (mode === 'timer') { try { a.currentTime = t; } catch (_) {} }
      stopBuffer();
      mode = 'audio'; document.body.classList.remove('silent', 'fallback'); };
    if (p && p.then) p.then(ok, () => { if (playing) setSilent(); }); else ok();
  }
  // Second way to make sound, for viewers that refuse <audio>: decode the same bytes with Web
  // Audio and play the buffer beside the timer. It cannot keep the pitch when the speed changes.
  let actx = null, src = null;
  const bufs = [], decoding = [];
  const note = $('#nosound');
  function wakeCtx() {                                // must be called from inside a tap
    const AC = window.AudioContext || window.webkitAudioContext;
    try { if (!actx && AC) actx = new AC(); if (actx && actx.resume) actx.resume(); } catch (_) { actx = null; }
  }
  function stopBuffer() { if (src) { try { src.stop(); } catch (_) {} src = null; } }
  function startBuffer() {
    stopBuffer();
    const n = pace, p = D.paces[n];
    if (!actx || !p.audio) return;
    if (!bufs[n]) {
      if (decoding[n]) return;
      decoding[n] = true;
      const got = b => { bufs[n] = b; if (playing && mode === 'timer' && n === pace) startBuffer(); };
      try { const pr = actx.decodeAudioData(bytes(p.audio).buffer, got, () => {}); if (pr && pr.catch) pr.catch(() => {}); } catch (_) {}
      return;
    }
    try {
      src = actx.createBufferSource();
      src.buffer = bufs[n];
      src.playbackRate.value = speed;
      src.connect(actx.destination);
      src.start(0, Math.min(Math.max(t, 0), bufs[n].duration - 0.02));
      if (actx.state === 'running') {
        document.body.classList.add('fallback');
        note.textContent = 'Backup sound in this viewer: pitch follows the speed';
      }
    } catch (_) { src = null; }
  }
  function setSilent() {
    mode = 'timer';
    note.textContent = 'No sound in this viewer \u00B7 open the file in Safari or Chrome';
    document.body.classList.remove('fallback');
    document.body.classList.add('silent');
    startBuffer();
  }
  function frame(now) {
    const dt = Math.min(1, (now - lastTick) / 1000 || 0);
    lastTick = now;
    if (playing) {
      if (mode === 'audio') t = auds[pace].currentTime;
      else if (mode === 'timer') { t += dt * speed; if (t >= total()) { t = total(); playing = false; stopBuffer(); ui(); } }
    }
    render();
    requestAnimationFrame(frame);
  }
  function fit() {
    const vp = $('#stagebox');
    scale = Math.min(vp.clientWidth / W, vp.clientHeight / H);
    stage.style.transform = `scale(${scale}) translate(-50%,-50%)`;
  }

  // ---------- controls ----------
  const playBtn = $('#play'), paceBox = $('#paces'), ticks = $('#ticks');
  let scrubbing = false;
  function ui() {
    playBtn.textContent = playing ? '❚❚' : '▶';
    $('#speed').textContent = speed.toFixed(2) + '×';
    [...paceBox.children].forEach((b, i) => b.classList.toggle('on', i === pace));
    ticks.innerHTML = D.paces[pace].starts.slice(1).map(x => `<i style="left:${x / total() * 100}%"></i>`).join('');
  }
  function play() {
    $('#poster').classList.add('gone');
    if (t >= total() - 0.05) t = 0;
    playing = true;
    wakeCtx();
    startAudio();
    ui();
  }
  function pause() { auds[pace].pause(); stopBuffer(); playing = false; clearTimeout(waitTimer); ui(); }
  const toggle = () => (playing ? pause() : play());
  function seek(x) { t = Math.min(Math.max(x, 0), total()); try { auds[pace].currentTime = t; } catch (_) {} $('#poster').classList.add('gone');
    if (playing && mode === 'timer') startBuffer(); }
  function setSpeed(v) { speed = clampSpeed(v); auds.forEach(a => { a.playbackRate = speed; });
    if (src) src.playbackRate.value = speed; ui(); }
  function setPace(n) {
    if (n === pace || !D.paces[n]) return;
    const i = locate(t), f = (t - D.paces[pace].starts[i]) / D.paces[pace].durs[i];
    const was = playing;
    auds[pace].pause(); stopBuffer();
    pace = n; cur = -1;
    t = D.paces[n].starts[i] + f * D.paces[n].durs[i];
    try { auds[n].currentTime = t; } catch (_) {}
    auds[n].playbackRate = speed;
    if (was) startAudio();
    ui();
  }
  D.paces.forEach((p, i) => {
    const b = document.createElement('button');
    b.innerHTML = `${esc(p.label)}<small>${p.ratio.toFixed(1)}×</small>`;
    b.title = `${p.label} voice, recorded natively (${p.ratio.toFixed(2)}× the normal pace)`;
    b.onclick = () => setPace(i);
    paceBox.appendChild(b);
  });
  if (D.paces.length < 2) paceBox.style.display = 'none';
  playBtn.onclick = toggle;
  $('#slower').onclick = () => setSpeed(speed - 0.25);
  $('#faster').onclick = () => setSpeed(speed + 0.25);
  $('#cc').onclick = e => { e.currentTarget.classList.toggle('on'); document.body.classList.toggle('nocc'); };
  $('#sc').onclick = e => { e.currentTarget.classList.toggle('on'); document.body.classList.toggle('noscript'); litAt = -2; fit(); };
  document.body.classList.add('nocc');
  $('#fs').onclick = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen && document.documentElement.requestFullscreen());
  scrub.addEventListener('input', () => { scrubbing = true; seek(scrub.value / 1000 * total()); });
  scrub.addEventListener('change', () => { scrubbing = false; });
  $('#stagebox').addEventListener('click', e => {
    if (e.target.closest('.copy')) {
      const b = e.target.closest('.copy'), text = b.closest('.code').querySelector('pre').textContent;
      const ok = () => { b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Copy'; }, 1500); };
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(ok, () => {});
      else { const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); ok(); } catch (_) {} ta.remove(); }
      return;
    }
    if (e.target.closest('.code') && !playing) return;   // let people select the prompt text
    toggle();
  });
  document.addEventListener('keydown', e => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key;
    if (k === ' ' || k === 'k') { e.preventDefault(); toggle(); }
    else if (k === 'ArrowLeft') seek(t - 5);
    else if (k === 'ArrowRight') seek(t + 5);
    else if (k === '[' || k === ',' || k === '-') setSpeed(speed - 0.25);
    else if (k === ']' || k === '.' || k === '=' || k === '+') setSpeed(speed + 0.25);
    else if (k >= '1' && k <= '9') setPace(+k - 1);
    else if (k === 'c') $('#cc').click();
    else if (k === 's') $('#sc').click();
    else if (k === 'f') $('#fs').click();
  });
  window.addEventListener('resize', fit);

  $('.p-title').textContent = D.title;
  $('.p-meta').textContent = `${mmss(D.paces[0].total)} · ${D.paces.map(p => p.label.toLowerCase()).join(', ')} voice` +
    ` · speed 0.25× to 3×`;
  $('.p-play').onclick = e => { e.stopPropagation(); play(); };
  if (still) { document.body.classList.add('still'); stage.classList.add('noanim'); }
  else if (t > 0) { $('#poster').classList.add('gone'); try { auds[pace].currentTime = t; } catch (_) {} }
  fit(); ui();
  if (hash.has('play') && !still) play();          // #play=1 starts at once (silently, if sound is refused)
  requestAnimationFrame(frame);
})();
