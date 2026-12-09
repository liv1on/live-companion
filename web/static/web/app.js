/* Живой собеседник — фронтенд без сборки.
 * Все данные приходят из /api (Django Ninja). Тексты выводятся через textContent.
 */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const AVATAR = $("app").dataset.avatarBase;

  // ---------- идентификатор собеседника ----------
  function getUserKey() {
    try {
      let k = localStorage.getItem("lc_user_key");
      if (!k) {
        k = "u-" + (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2));
        localStorage.setItem("lc_user_key", k);
      }
      return k;
    } catch {
      return "u-" + Math.random().toString(36).slice(2);
    }
  }
  const USER = new URLSearchParams(location.search).get("user") || getUserKey();

  // ---------- API ----------
  class ApiError extends Error {
    constructor(status, body) { super(body?.detail || `HTTP ${status}`); this.status = status; this.body = body; }
  }
  async function api(path, { method = "GET", body } = {}) {
    let res;
    try {
      res = await fetch("/api" + path, {
        method,
        headers: body ? { "Content-Type": "application/json" } : {},
        body: body ? JSON.stringify(body) : undefined,
      });
    } catch (e) {
      throw new ApiError(0, { detail: "Нет связи с сервером" });
    }
    let data = null;
    try { data = await res.json(); } catch { /* пусто */ }
    if (!res.ok) throw new ApiError(res.status, data);
    return data;
  }

  // ---------- аватар ----------
  // Реакция LLM → поза из листа + эффект. Для грусти и усталости отдельных поз нет,
  // поэтому используются близкие позы с фильтром.
  const REACTIONS = {
    calm: { img: "calm" },
    happy: { img: "happy" },
    excited: { img: "excited", fx: "✨" },
    laugh: { img: "laugh", cls: "laugh", fx: "✨" },
    surprised: { img: "surprised", cls: "surprised", fx: "❗" },
    shocked: { img: "shocked", cls: "surprised" },
    sad: { img: "pensive", cls: "sad", fx: "💧" },
    annoyed: { img: "skeptical", cls: "annoyed", fx: "💢" },
    tired: { img: "calm", cls: "tired", fx: "💤" },
    thinking: { img: "thinking" },
    confused: { img: "confused", cls: "confused", fx: "❓" },
    wave: { img: "wave" },
    idea: { img: "idea", fx: "💡" },
    ok: { img: "ok" },
    proud: { img: "proud" },
    explain: { img: "explain" },
  };
  const REACTION_LABELS = {
    happy: "😊 обрадовался", excited: "🤩 в восторге", laugh: "😂 смеётся", surprised: "😮 удивился",
    sad: "😔 грустит", annoyed: "😠 задело", tired: "😴 устал", thinking: "🤔 задумался",
    confused: "😵 растерялся", idea: "💡 про новость", ok: "👌 учёл просьбу", wave: "👋 написал первым",
  };
  const MOOD_COLORS = { happy: "#22d3ee", calm: "#3b82f6", sad: "#8b5cf6", annoyed: "#f97316", tired: "#64748b" };

  const state = { mood: null, reactionTimer: null, busy: false, attachedNews: null, style: null, lastStatusOk: true };

  function baseExpression(m) {
    if (!m) return "calm";
    if (m.irritation > 0.5) return "annoyed";
    if (m.energy < -0.4) return "tired";
    if (m.valence < -0.3) return "sad";
    if (m.valence > 0.6) return "happy";
    return "calm";
  }
  function spriteUrl(name) { return `${AVATAR}${(REACTIONS[name] || REACTIONS.calm).img}.webp`; }

  function showAvatar(name) {
    const r = REACTIONS[name] || REACTIONS.calm;
    const img = $("avatarImg"), stage = $("avatarStage");
    const url = spriteUrl(name);
    stage.className = "avatar-stage";
    void stage.offsetWidth; // перезапуск анимации
    if (r.cls) stage.classList.add(r.cls);
    $("avatarFx").innerHTML = "";
    if (r.fx) { const s = document.createElement("span"); s.textContent = r.fx; $("avatarFx").appendChild(s); }
    if (!img.src.endsWith(url)) {
      img.classList.add("swap");
      setTimeout(() => { img.src = url; img.classList.remove("swap"); }, 160);
    }
    $("headAvatar").src = url;
  }

  /** Реакция на событие: показать на несколько секунд, затем вернуться к выражению по настроению. */
  function react(name, caption, holdMs = 4500) {
    clearTimeout(state.reactionTimer);
    showAvatar(name);
    if (caption !== undefined) $("reactionCaption").textContent = caption || "";
    if (name !== "thinking") {
      state.reactionTimer = setTimeout(() => showAvatar(baseExpression(state.mood)), holdMs);
    }
  }

  // ---------- настроение ----------
  function renderMood(m) {
    if (!m) return;
    state.mood = m;
    $("moodLabel").textContent = m.label;
    const exp = baseExpression(m);
    document.documentElement.style.setProperty("--mood", MOOD_COLORS[exp] || MOOD_COLORS.calm);
    const bars = [
      ["Радость", m.valence, -1, 1, "#22d3ee", "#8b5cf6"],
      ["Энергия", m.energy, -1, 1, "#4ade80", "#64748b"],
      ["Раздражение", m.irritation, 0, 1, "#f97316", "#f97316"],
    ];
    const box = $("moodBars");
    box.innerHTML = "";
    for (const [label, v, lo, hi, pos, neg] of bars) {
      const row = document.createElement("div");
      row.className = "bar";
      row.title = `${label}: ${v.toFixed(2)}`;
      const l = document.createElement("span"); l.textContent = label;
      const track = document.createElement("div"); track.className = "bar-track" + (lo === 0 ? " from-zero" : "");
      const fill = document.createElement("div"); fill.className = "bar-fill";
      if (lo === 0) { fill.style.left = "0"; fill.style.width = `${v * 100}%`; fill.style.background = pos; }
      else {
        const w = Math.abs(v) * 50;
        fill.style.width = `${w}%`;
        fill.style.left = v >= 0 ? "50%" : `${50 - w}%`;
        fill.style.background = v >= 0 ? pos : neg;
      }
      track.appendChild(fill); row.append(l, track); box.appendChild(row);
    }
    $("moodReason").textContent = m.last_reason ? `Последнее: ${m.last_reason}` : "";
  }

  // ---------- сообщения ----------
  const fmtTime = (iso) => new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  const fmtDate = (iso) => new Date(iso).toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

  function sourceCard(n, label = "Реальная новость") {
    const a = document.createElement("a");
    a.className = "source"; a.href = n.url; a.target = "_blank"; a.rel = "noopener noreferrer";
    const top = document.createElement("div"); top.className = "source-top";
    top.textContent = `📰 ${label} · ${n.source}`;
    const t = document.createElement("div"); t.className = "source-title"; t.textContent = n.title;
    const link = document.createElement("span"); link.className = "source-link"; link.textContent = "Открыть источник ↗";
    a.append(top, t, link);
    return a;
  }

  function messageEl(m) {
    const el = document.createElement("div");
    el.className = `msg ${m.role}`;
    el.dataset.id = m.id ?? "";
    if (m.role === "user" && m.status === "error") el.classList.add("error");
    if (m.role === "user" && m.status === "pending") el.classList.add("pending");

    if (m.role === "character") {
      const av = document.createElement("img");
      av.className = "msg-avatar"; av.alt = "";
      av.src = spriteUrl(m.uiReaction || (m.initiative ? "wave" : (m.news?.length ? "idea" : (m.reaction || "calm"))));
      el.appendChild(av);
    }
    const wrap = document.createElement("div"); wrap.className = "bubble-wrap";
    if (m.about_news) wrap.appendChild(sourceCard(m.about_news, "Обсуждаем новость"));
    const b = document.createElement("div"); b.className = "bubble"; b.textContent = m.text;
    wrap.appendChild(b);
    for (const n of m.news || []) wrap.appendChild(sourceCard(n));

    const meta = document.createElement("div"); meta.className = "meta";
    if (m.created_at) meta.append(fmtTime(m.created_at));
    if (m.role === "character") {
      const r = m.uiReaction || (m.initiative ? "wave" : m.news?.length ? "idea" : m.reaction);
      if (REACTION_LABELS[r]) { const t = document.createElement("span"); t.className = "tag"; t.textContent = REACTION_LABELS[r]; meta.appendChild(t); }
    }
    if (m.role === "user" && m.status === "pending") meta.append(" · отправляется…");
    wrap.appendChild(meta);

    if (m.role === "user" && m.status === "error") {
      const err = document.createElement("div"); err.className = "err";
      err.textContent = m.localOnly ? "Не отправлено: нет связи с сервером." : "Айдар не смог ответить. Сообщение сохранено.";
      const btn = document.createElement("button"); btn.className = "retry"; btn.type = "button"; btn.textContent = "Повторить";
      btn.addEventListener("click", () => retry(m, el));
      err.appendChild(btn);
      wrap.appendChild(err);
    }
    el.appendChild(wrap);
    return el;
  }

  function addMessage(m) {
    $("emptyState")?.remove();
    const el = messageEl(m);
    $("messages").appendChild(el);
    scrollDown();
    return el;
  }
  function replaceMessage(oldEl, m) { const el = messageEl(m); oldEl.replaceWith(el); return el; }
  function scrollDown() { const box = $("messages"); requestAnimationFrame(() => { box.scrollTop = box.scrollHeight; }); }

  function setTyping(on) {
    $("typing")?.remove();
    const st = $("chatStatus");
    if (on) {
      const t = document.createElement("div"); t.className = "typing"; t.id = "typing";
      const av = document.createElement("img"); av.className = "msg-avatar"; av.alt = ""; av.src = spriteUrl("thinking");
      const b = document.createElement("div"); b.className = "bubble"; b.innerHTML = "<i></i><i></i><i></i>";
      t.append(av, b); $("messages").appendChild(t); scrollDown();
      st.className = "chat-status typing"; st.lastChild.textContent = " печатает…";
      react("thinking", "думает…");
    } else {
      st.className = "chat-status" + (state.lastStatusOk ? "" : " offline");
      st.lastChild.textContent = state.lastStatusOk ? " на связи" : " сервис недоступен";
    }
  }

  // ---------- отправка ----------
  async function send(text, newsId) {
    if (state.busy) return;
    state.busy = true; $("sendBtn").disabled = true;
    const local = { role: "user", text, status: "pending", created_at: new Date().toISOString(),
                    about_news: state.attachedNews };
    let el = addMessage(local);
    setTyping(true);
    try {
      const body = { user_key: USER, text };
      if (newsId) body.news_id = newsId;
      const r = await api("/chat", { method: "POST", body });
      el = replaceMessage(el, r.user_message);
      handleReply(r);
    } catch (e) {
      handleFailure(e, el, local);
    } finally {
      setTyping(false);
      state.busy = false; $("sendBtn").disabled = false;
    }
  }

  async function retry(m, el) {
    if (state.busy) return;
    if (m.localOnly || !m.id) { // до сервера не дошло — отправляем заново
      el.remove();
      return send(m.text, m.about_news?.id);
    }
    state.busy = true;
    el.classList.remove("error"); el.classList.add("pending");
    setTyping(true);
    try {
      const r = await api(`/messages/${m.id}/retry?user_key=${encodeURIComponent(USER)}`, { method: "POST" });
      replaceMessage(el, r.user_message);
      handleReply(r);
    } catch (e) {
      handleFailure(e, el, m);
    } finally {
      setTyping(false); state.busy = false;
    }
  }

  function handleReply(r) {
    state.lastStatusOk = true;
    renderMood(r.mood);
    let reaction = r.reply.reaction || "calm";
    if (r.reply.news?.length) reaction = "idea";
    else if (r.style_changed) reaction = "ok";
    else if (reaction === "happy" && (r.mood_change?.delta.valence || 0) >= 0.15) reaction = "excited";
    addMessage({ ...r.reply, uiReaction: reaction });
    react(reaction, r.mood_change ? captionFor(r.mood_change) : "");
    refreshPanels();
  }

  function handleFailure(e, el, m) {
    state.lastStatusOk = false;
    if (e.status === 503 && e.body?.user_message) {
      replaceMessage(el, e.body.user_message); // сервер сохранил сообщение со статусом error
    } else {
      replaceMessage(el, { ...m, status: "error", localOnly: true });
    }
    react("confused", e.status === 503 ? "не смог ответить — повтори позже" : "нет связи с сервером", 6000);
    toast(e.message);
  }

  function captionFor(mc) {
    const d = mc.delta, sum = d.valence + d.energy - d.irritation;
    const arrow = sum > 0.01 ? "↑" : sum < -0.01 ? "↓" : "→";
    return `${arrow} ${mc.reason}`;
  }

  // ---------- панели ----------
  async function refreshPanels() {
    try { renderState(await api(`/state?user_key=${encodeURIComponent(USER)}`), false); }
    catch { /* панели не критичны */ }
  }

  function renderState(s, withMessages) {
    renderMood(s.mood);
    if (withMessages) {
      const box = $("messages"); box.innerHTML = "";
      if (!s.messages.length) box.innerHTML = '<div class="empty" id="emptyState">Пока пусто</div>';
      for (const m of s.messages) box.appendChild(messageEl(m));
      scrollDown();
    }
    // память
    list($("facts"), s.facts, (f) => {
      const li = document.createElement("li");
      const k = document.createElement("span"); k.className = "k"; k.textContent = f.key.replaceAll("_", " ");
      li.append(k, f.value); return li;
    }, "Пока ничего. Расскажи о себе — он запомнит.");
    list($("events"), s.events, (e) => {
      const li = document.createElement("li");
      const t = document.createElement("time"); t.textContent = fmtDate(e.happened_at);
      li.append(t, e.summary); return li;
    }, "Пока ничего не произошло. Нажми «Прошли сутки».");
    // истории
    list($("arcs"), s.arcs, (a) => {
      const li = document.createElement("li");
      li.textContent = a.title;
      const sm = document.createElement("small");
      sm.textContent = a.status === "finished" ? "завершена" : a.step ? `шаг ${a.step} из 5` : "ещё не началась";
      const p = document.createElement("div"); p.className = "progress";
      for (let i = 0; i < 5; i++) { const b = document.createElement("i"); if (i < a.step) b.className = "on"; p.appendChild(b); }
      li.append(sm, p); return li;
    }, "—");
    // журнал настроения
    list($("moodLog"), s.mood_log, (e) => {
      const li = document.createElement("li");
      const t = document.createElement("time");
      t.textContent = `${fmtDate(e.created_at)} · ${{ conversation: "разговор", life_event: "событие в жизни", news: "новость", decay: "время" }[e.source] || e.source}`;
      const d = document.createElement("div");
      d.append(...deltaSpans(e.delta));
      li.append(t, e.reason, d); return li;
    }, "Настроение пока не менялось.");
    // стиль
    state.style = s.style;
    renderStyle(s.style, s.style_log);
  }

  function deltaSpans(d) {
    const names = { valence: "радость", energy: "энергия", irritation: "раздражение" };
    const out = [];
    for (const [k, v] of Object.entries(d)) {
      if (Math.abs(v) < 0.005) continue;
      const s = document.createElement("span");
      const good = k === "irritation" ? v < 0 : v > 0;
      s.className = good ? "delta-up" : "delta-down";
      s.textContent = `${names[k]} ${v > 0 ? "+" : ""}${v.toFixed(2)}  `;
      out.push(s);
    }
    return out;
  }

  function list(ul, items, render, emptyText) {
    ul.innerHTML = "";
    if (!items?.length) { const li = document.createElement("li"); li.className = "empty-note"; li.textContent = emptyText; li.style.background = "none"; li.style.border = "0"; ul.appendChild(li); return; }
    for (const it of items) ul.appendChild(render(it));
  }

  // ---------- стиль ----------
  const STYLE_LABELS = {
    verbosity: ["Длина ответов", "коротко", "развёрнуто"],
    initiative: ["Инициатива", "отвечает", "сам заводит темы"],
    humor: ["Юмор", "сдержанно", "много шуток"],
    emoji: ["Эмодзи", "без", "часто"],
    slang: ["Кыргызские словечки", "редко", "часто"],
  };
  let styleTimer = null;
  function renderStyle(st, log) {
    const box = $("styleSliders"); box.innerHTML = "";
    for (const [p, [label, lo, hi]] of Object.entries(STYLE_LABELS)) {
      const [min, max] = st.limits[p];
      box.appendChild(slider(p, label, st.params[p], min, max, `${lo} · ${hi}`, `предел ${min}–${max}`));
    }
    const tb = $("topicSliders"); tb.innerHTML = "";
    for (const [t, info] of Object.entries(st.topics)) {
      tb.appendChild(slider(`topic:${t}`, info.label, info.weight, -1, 1, "реже · чаще", ""));
    }
    list($("styleLog"), log, (c) => {
      const li = document.createElement("li");
      const t = document.createElement("time");
      t.textContent = `${fmtDate(c.created_at)} · ${{ feedback: "твоя просьба", conversation: "по разговору", manual: "вручную", reset: "сброс" }[c.source]}`;
      const what = c.param === "*" ? "Всё вернулось к исходному стилю" :
        `${(STYLE_LABELS[c.param]?.[0]) || (st.topics[c.param.replace("topic:", "")]?.label) || c.param}: ${c.old_value} → ${c.new_value}`;
      const r = document.createElement("div"); r.className = "hint"; r.style.margin = "2px 0 0"; r.textContent = c.reason;
      li.append(t, what, r); return li;
    }, "Изменений пока не было.");
  }

  function slider(param, label, value, min, max, ends, note) {
    const wrap = document.createElement("div"); wrap.className = "slider";
    const l = document.createElement("label");
    const name = document.createElement("b"); name.style.fontWeight = 500; name.textContent = label;
    const val = document.createElement("span"); val.textContent = value.toFixed(2);
    l.append(name, val);
    const input = document.createElement("input");
    Object.assign(input, { type: "range", min, max, step: 0.05, value });
    input.setAttribute("aria-label", label);
    input.addEventListener("input", () => { val.textContent = Number(input.value).toFixed(2); });
    input.addEventListener("change", () => {
      clearTimeout(styleTimer);
      styleTimer = setTimeout(async () => {
        try {
          const r = await api("/style", { method: "PATCH", body: { user_key: USER, params: { [param]: Number(input.value) } } });
          renderStyle(r, r.log);
          toast("Стиль обновлён");
        } catch (e) { toast(e.message); }
      }, 200);
    });
    const lim = document.createElement("div"); lim.className = "limits";
    const a = document.createElement("span"); a.textContent = ends;
    const b = document.createElement("span"); b.textContent = note;
    lim.append(a, b);
    wrap.append(l, input, lim);
    return wrap;
  }

  // ---------- новости ----------
  async function loadNews(refresh = true) {
    $("newsHint").textContent = "Загружаю…";
    try {
      const r = await api(`/news?refresh=${refresh}`);
      const failed = Object.entries(r.refresh || {}).filter(([, v]) => String(v).startsWith("ошибка")).map(([k]) => k);
      $("newsHint").textContent = failed.length ? `Не ответили: ${failed.join(", ")}. Показаны сохранённые новости.` : "Из RSS местных СМИ. Нажми «Обсудить», чтобы спросить мнение Айдара.";
      list($("newsList"), r.items, (n) => {
        const li = document.createElement("li");
        const src = document.createElement("div"); src.className = "src";
        src.textContent = `${n.source}${n.published_at ? " · " + fmtDate(n.published_at) : ""}`;
        const t = document.createElement("div"); t.className = "title"; t.textContent = n.title;
        const act = document.createElement("div"); act.className = "actions";
        const d = document.createElement("button"); d.className = "btn btn-sm"; d.type = "button"; d.textContent = "💬 Обсудить";
        d.addEventListener("click", () => attachNews(n));
        const a = document.createElement("a"); a.href = n.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = "Источник ↗";
        act.append(d, a);
        li.append(src, t, act); return li;
      }, "Новостей нет: ленты недоступны. Айдар в таком случае честно скажет, что не в курсе.");
    } catch (e) {
      $("newsHint").textContent = "Не удалось загрузить новости: " + e.message;
    }
  }

  function attachNews(n) {
    state.attachedNews = n;
    const box = $("composerNews"); box.hidden = false; box.innerHTML = "";
    const s = document.createElement("span"); s.textContent = `📰 ${n.title}`;
    const x = document.createElement("button"); x.type = "button"; x.className = "icon-btn"; x.style.width = x.style.height = "26px"; x.textContent = "✕";
    x.setAttribute("aria-label", "Убрать новость");
    x.addEventListener("click", detachNews);
    box.append(s, x);
    $("fullReset").addEventListener("click", async () => {
    const b = $("fullReset");
    if (b.dataset.armed !== "1") { b.dataset.armed = "1"; b.textContent = "Точно? Нажми ещё раз"; setTimeout(() => { b.dataset.armed = ""; b.textContent = "Сбросить всё"; }, 4000); return; }
    try { await api("/debug/reset", { method: "POST", body: { user_key: USER } }); location.reload(); }
    catch (e) { toast(e.status === 404 ? "Сброс доступен только при DJANGO_DEBUG=1" : e.message); }
  });

  const input = $("input");
    if (!input.value.trim()) input.value = "Видел эту новость? Что думаешь?";
    closeDrawers(); input.focus();
  }
  function detachNews() { state.attachedNews = null; $("composerNews").hidden = true; }

  // ---------- открытие чата / перемотка ----------
  async function openSession(afterSkip = false) {
    try {
      const r = await api("/session/open", { method: "POST", body: { user_key: USER } });
      renderMood(r.mood);
      if (r.events?.length) {
        const b = $("banner"); b.hidden = false; b.innerHTML = "";
        const h = document.createElement("b"); h.textContent = `Пока тебя не было (${Math.round(r.hours_away)} ч) — вымышленная жизнь Айдара:`;
        b.appendChild(h);
        for (const e of r.events) { const p = document.createElement("div"); p.textContent = "• " + e.summary; b.appendChild(p); }
        setTimeout(() => { b.hidden = true; }, 15000);
      } else if (afterSkip) {
        toast("За это время ничего особенного не случилось");
      }
      if (r.opener) { addMessage(r.opener); react("wave", "написал первым"); }
      refreshPanels();
    } catch (e) {
      toast("Не удалось открыть сессию: " + e.message);
    }
  }

  $("skipBtn").addEventListener("click", async () => {
    $("skipBtn").disabled = true;
    try {
      await api("/debug/skip", { method: "POST", body: { user_key: USER, hours: 24 } });
      toast("⏩ Прошли сутки…");
      await openSession(true);
    } catch (e) {
      toast(e.status === 404 ? "Перемотка доступна только при DJANGO_DEBUG=1" : e.message);
    } finally { $("skipBtn").disabled = false; }
  });

  // ---------- мелочи интерфейса ----------
  let toastTimer;
  function toast(text) {
    const t = $("toast"); t.textContent = text; t.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, 3500);
  }

  function openDrawer(id) { $(id).classList.add("open"); $("scrim").hidden = false; }
  function closeDrawers() { for (const id of ["sideLeft", "sideRight"]) $(id).classList.remove("open"); $("scrim").hidden = true; }
  document.querySelectorAll("[data-open]").forEach((b) => b.addEventListener("click", () => openDrawer(b.dataset.open)));
  document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", closeDrawers));
  $("scrim").addEventListener("click", closeDrawers);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawers(); });

  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + t.dataset.tab));
    if (t.dataset.tab === "news" && !$("newsList").children.length) loadNews();
  }));
  $("newsRefresh").addEventListener("click", () => loadNews(true));
  $("styleReset").addEventListener("click", async () => {
    try { const r = await api("/style/reset", { method: "POST", body: { user_key: USER } }); renderStyle(r, r.log); toast("Стиль сброшен к исходному"); react("ok", "вернулся к своему обычному стилю"); }
    catch (e) { toast(e.message); }
  });

  $("fullReset").addEventListener("click", async () => {
    const b = $("fullReset");
    if (b.dataset.armed !== "1") { b.dataset.armed = "1"; b.textContent = "Точно? Нажми ещё раз"; setTimeout(() => { b.dataset.armed = ""; b.textContent = "Сбросить всё"; }, 4000); return; }
    try { await api("/debug/reset", { method: "POST", body: { user_key: USER } }); location.reload(); }
    catch (e) { toast(e.status === 404 ? "Сброс доступен только при DJANGO_DEBUG=1" : e.message); }
  });

  const input = $("input");
  input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 140) + "px"; });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
  });
  $("composer").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) { toast("Напиши что-нибудь"); return; }
    if (state.busy) return;
    const newsId = state.attachedNews?.id;
    input.value = ""; input.style.height = "auto";
    send(text, newsId).then(() => detachNews());
  });

  // ---------- старт ----------
  async function init() {
    try {
      const [p, h] = await Promise.all([api("/persona"), api("/health")]);
      $("heroAge").textContent = `${p.age} лет`;
      $("heroSub").textContent = `${p.city} · бариста`;
      const colors = ["#fbbf24", "#f472b6", "#4ade80", "#60a5fa"];
      list($("friends"), p.friends, (f, i) => {
        const li = document.createElement("li");
        const dot = document.createElement("span"); dot.className = "friend-dot"; dot.textContent = f.name[0];
        dot.style.background = colors[p.friends.indexOf(f) % colors.length];
        const d = document.createElement("div"); d.textContent = f.name;
        const sm = document.createElement("small"); sm.textContent = f.relation; d.appendChild(sm);
        li.append(dot, d); return li;
      }, "—");
      const pill = $("llmPill");
      pill.textContent = h.llm.provider === "mock" ? "тестовый режим" : `${h.llm.provider} · ${h.llm.model}`;
      pill.classList.toggle("mock", h.llm.provider === "mock");
      const s = await api(`/state?user_key=${encodeURIComponent(USER)}`);
      renderState(s, true);
      showAvatar(baseExpression(s.mood));
    } catch (e) {
      $("messages").innerHTML = "";
      const d = document.createElement("div"); d.className = "empty";
      d.textContent = "Не удалось загрузить данные: " + e.message + ". Проверь, что сервер запущен.";
      $("messages").appendChild(d);
      return;
    }
    await openSession();
  }
  init();
})();
