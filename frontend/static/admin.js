"use strict";
// Админ-панель (#/admin). Подключается после app.js и использует его общие функции:
// api, esc, fmtDate, toast, msg, routes, forms, actions, need, route.

const plural = (n, one, few, many) => {
  const m10 = n % 10, m100 = n % 100;
  return `${n} ${m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many}`;
};
const ROLE = { participant: "Участник", moderator: "Модератор", admin: "Администратор" };
const adm = { tab: "overview", q: "", role: "", active: "", page: 1, ostatus: "", oq: "" };

function needAdmin() { need(); if (!me.is_admin) throw { status: 403 }; }

async function adminPage() {
  needAdmin();
  app.className = "wide";
  const tabs = { overview: "Обзор", users: "Пользователи", categories: "Категории", offers: "Предложения" };
  app.innerHTML = `<div class="page-head"><h1>Админ-панель</h1>
      <a class="btn sec" href="/admin/" target="_blank" rel="noopener">Django-админка ↗</a></div>
    <div class="tabs">${Object.entries(tabs).map(([k, v]) =>
      `<button class="${adm.tab === k ? "" : "sec"}" data-act="admtab" data-t="${k}">${v}</button>`).join("")}</div>
    <div id="adm"><p class="muted">Загрузка…</p></div>`;
  await ({ overview: admOverview, users: admUsers, categories: admCategories, offers: admOffers })[adm.tab]();
}

// ---------- обзор ----------
const stat = (label, value, hint = "") =>
  `<div class="stat"><div class="stat-value">${value}</div><div class="stat-label">${label}</div>${hint ? `<div class="muted">${hint}</div>` : ""}</div>`;

function bars(rows, labelKey, valueKey) {
  const max = Math.max(1, ...rows.map(r => r[valueKey]));
  return `<div class="bars">${rows.map(r => `<div class="bar-row"><span class="bar-label">${esc(r[labelKey])}</span>
    <span class="bar"><span style="width:${(r[valueKey] / max) * 100}%"></span></span><b>${r[valueKey]}</b></div>`).join("")}</div>`;
}

async function admOverview() {
  const d = await api("/admin/stats");
  const R = d.requests.by_status, O = d.offers.by_status;
  const regs = d.registrations.map(r => ({ day: new Date(r.date).toLocaleDateString("ru-RU", { day: "numeric", month: "short" }), count: r.count }));
  $("#adm").innerHTML = `
    <div class="stats">
      ${stat("пользователей", d.users.total, `+${d.users.new_7d} за неделю`)}
      ${stat("активных предложений", O.active, `всего ${d.offers.total}`)}
      ${stat("завершённых встреч", R.completed, `заявок всего ${d.requests.total}`)}
      ${stat("средняя оценка", d.reviews.avg ? d.reviews.avg.toFixed(2) : "—", `отзывов: ${d.reviews.count}`)}
      ${stat("открытых жалоб", d.reports_open, d.reports_open ? '<a href="#/moderation">к модерации</a>' : "")}
      ${stat("через Google", d.users.google, `заблокировано: ${d.users.blocked}`)}
    </div>
    <div class="grid2">
      <section class="card"><h3>Регистрации за 14 дней</h3>${bars(regs, "day", "count")}</section>
      <section class="card"><h3>Заявки по статусам</h3>${bars(Object.entries(R).map(([k, v]) => ({ k: STATUS[k], v })), "k", "v")}</section>
      <section class="card"><h3>Активные предложения по категориям</h3>${bars(d.categories, "name", "offers_count")}</section>
      <section class="card"><h3>Роли</h3>${bars(Object.entries(d.users.by_role).map(([k, v]) => ({ k: ROLE[k], v })), "k", "v")}
        <h3>Лучшие авторы</h3>${d.top_authors.length ? `<ol>${d.top_authors.map(a => `<li><a href="#/user/${a.id}">${esc(a.name)}</a> — ${plural(a.completed, "встреча", "встречи", "встреч")}</li>`).join("")}</ol>` : '<p class="muted">Пока нет завершённых встреч.</p>'}
      </section>
    </div>`;
}

// ---------- пользователи ----------
async function admUsers() {
  const p = new URLSearchParams({ page: adm.page });
  if (adm.q) p.set("q", adm.q);
  if (adm.role) p.set("role", adm.role);
  if (adm.active) p.set("is_active", adm.active);
  const d = await api("/admin/users?" + p);
  $("#adm").innerHTML = `
    <form data-form="admusers" class="filters">
      <input name="q" placeholder="Логин, имя или email" value="${esc(adm.q)}">
      <select name="role"><option value="">Все роли</option>${opts(ROLE, adm.role)}</select>
      <select name="active"><option value="">Все</option>${opts({ true: "Активные", false: "Заблокированные" }, adm.active)}</select>
      <button>Найти</button></form>
    <p class="muted">Найдено: ${d.count}</p>
    <div class="table-wrap"><table class="table">
      <thead><tr><th>Пользователь</th><th>Email</th><th>Роль</th><th>Активность</th><th>Регистрация</th><th></th></tr></thead>
      <tbody>${d.results.map(u => {
        const self = u.id === me.id;
        return `<tr class="${u.is_active ? "" : "row-off"}">
          <td><a href="#/user/${u.id}">${esc(u.name)}</a><div class="muted">@${esc(u.username)}${u.google_linked ? " · Google" : ""}${u.is_superuser ? " · суперпользователь" : ""}</div></td>
          <td>${esc(u.email)}</td>
          <td><select data-act="admrole" data-id="${u.id}" ${self ? "disabled" : ""}>${opts(ROLE, u.role)}</select></td>
          <td class="muted">${plural(u.offers_count, "предложение", "предложения", "предложений")} · ${plural(u.requests_count, "заявка", "заявки", "заявок")}<br>вход: ${u.last_login ? fmtDate(u.last_login) : "—"}</td>
          <td class="muted">${fmtDate(u.date_joined)}</td>
          <td>${self ? '<span class="muted">это вы</span>' : u.is_active
            ? `<button class="danger" data-act="admblock" data-id="${u.id}" data-on="0">Заблокировать</button>`
            : `<button class="sec" data-act="admblock" data-id="${u.id}" data-on="1">Разблокировать</button>`}</td></tr>`;
      }).join("") || '<tr><td colspan="6" class="muted">Никого не найдено.</td></tr>'}</tbody></table></div>
    ${pager(d, "admpage")}`;
}
function pager(d, act) {
  if (!d.previous && !d.next) return "";
  return `<div class="row pager"><button class="sec" data-act="${act}" data-p="${adm.page - 1}" ${d.previous ? "" : "disabled"}>← Назад</button>
    <span class="muted">стр. ${adm.page} из ${Math.ceil(d.count / 10)}</span>
    <button class="sec" data-act="${act}" data-p="${adm.page + 1}" ${d.next ? "" : "disabled"}>Вперёд →</button></div>`;
}

// ---------- категории ----------
async function admCategories() {
  const cats = await api("/admin/categories");
  $("#adm").innerHTML = `
    <form data-form="admcat" class="inline card">
      <input name="name" placeholder="Название новой категории" style="flex:1" maxlength="60">
      <button>Добавить</button><small class="err" data-err="name"></small><span class="form-msg err"></span></form>
    <div class="table-wrap"><table class="table"><thead><tr><th>Название</th><th>Slug</th><th>Предложений</th><th></th></tr></thead>
    <tbody>${cats.map(c => `<tr><td>${esc(c.name)}</td><td class="muted">${esc(c.slug)}</td><td>${c.offers_count}</td>
      <td class="row"><button class="sec" data-act="admcatedit" data-id="${c.id}" data-name="${esc(c.name)}">Переименовать</button>
      <button class="danger" data-act="admcatdel" data-id="${c.id}" ${c.offers_count ? 'disabled title="В категории есть предложения"' : ""}>Удалить</button></td></tr>`).join("")}</tbody></table></div>`;
}

// ---------- предложения ----------
async function admOffers() {
  const p = new URLSearchParams({ page: adm.page });
  if (adm.ostatus) p.set("status", adm.ostatus);
  if (adm.oq) p.set("q", adm.oq);
  const d = await api("/admin/offers?" + p);
  $("#adm").innerHTML = `
    <form data-form="admoffers" class="filters">
      <input name="q" placeholder="Тема или автор" value="${esc(adm.oq)}">
      <select name="status"><option value="">Все статусы</option>${opts(OSTATUS, adm.ostatus)}</select><button>Найти</button></form>
    <div class="table-wrap"><table class="table"><thead><tr><th>Предложение</th><th>Автор</th><th>Статус</th><th>Заявки / жалобы</th><th></th></tr></thead>
    <tbody>${d.results.map(o => `<tr><td><a href="#/offer/${o.id}">${esc(o.title)}</a><div class="muted">${esc(o.category_name)} · ${fmtDate(o.created_at)}</div></td>
      <td><a href="#/user/${o.author}">${esc(o.author_name)}</a></td>
      <td><span class="tag tag-${o.status}">${OSTATUS[o.status]}</span>${o.hidden_reason ? `<div class="muted">${esc(o.hidden_reason)}</div>` : ""}</td>
      <td>${o.requests_count} / ${o.reports_open ? `<b class="err-text">${o.reports_open}</b>` : 0}</td>
      <td>${o.status === "hidden" ? `<button class="sec" data-act="admunhide" data-id="${o.id}">Вернуть</button>`
        : `<button class="danger" data-act="admhide" data-id="${o.id}">Скрыть</button>`}</td></tr>`).join("")
      || '<tr><td colspan="5" class="muted">Ничего не найдено.</td></tr>'}</tbody></table></div>
    ${pager(d, "admpage")}`;
}

// ---------- регистрация маршрута, форм и кнопок ----------
routes.push([/^#\/admin$/, adminPage]);

Object.assign(forms, {
  async admusers(f, d) { Object.assign(adm, { q: d.get("q").trim(), role: d.get("role"), active: d.get("active"), page: 1 }); await admUsers(); },
  async admoffers(f, d) { Object.assign(adm, { oq: d.get("q").trim(), ostatus: d.get("status"), page: 1 }); await admOffers(); },
  async admcat(f, d) { await api("/admin/categories", { method: "POST", body: { name: d.get("name") } }); toast("Категория добавлена"); await admCategories(); },
});

Object.assign(actions, {
  admtab: el => { adm.tab = el.dataset.t; adm.page = 1; route(); },
  async admpage(el) { adm.page = +el.dataset.p; await (adm.tab === "users" ? admUsers() : admOffers()); },
  async admblock(el) {
    const on = el.dataset.on === "1";
    if (!on && !confirm("Заблокировать пользователя? Он сразу потеряет доступ к сайту.")) return;
    await api(`/admin/users/${el.dataset.id}`, { method: "PATCH", body: { is_active: on } });
    toast(on ? "Пользователь разблокирован" : "Пользователь заблокирован"); await admUsers();
  },
  async admcatedit(el) {
    const name = prompt("Новое название категории:", el.dataset.name); if (!name || name === el.dataset.name) return;
    await api(`/admin/categories/${el.dataset.id}`, { method: "PATCH", body: { name } }); await admCategories();
  },
  async admcatdel(el) {
    if (!confirm("Удалить категорию?")) return;
    await api(`/admin/categories/${el.dataset.id}`, { method: "DELETE" }); toast("Категория удалена"); await admCategories();
  },
  async admhide(el) {
    const reason = prompt("Причина скрытия (увидит автор):"); if (!reason) return;
    await api(`/moderation/offers/${el.dataset.id}/hide`, { method: "POST", body: { reason } }); await admOffers();
  },
  async admunhide(el) { await api(`/moderation/offers/${el.dataset.id}/unhide`, { method: "POST" }); await admOffers(); },
});

// смена роли — через select, поэтому слушаем change
document.addEventListener("change", async e => {
  const el = e.target.closest('[data-act="admrole"]');
  if (!el) return;
  try {
    await api(`/admin/users/${el.dataset.id}`, { method: "PATCH", body: { role: el.value } });
    toast(`Роль изменена: ${ROLE[el.value]}`);
  } catch (err) { toast(msg(err)); await admUsers(); }
});
