// ===== 1-qism: asosiy holat, API, do'kon, ijaralar =====
const tg = window.Telegram && window.Telegram.WebApp;
if (tg) { tg.ready(); tg.expand(); }

let GIFTS = [], PRODUCTS = [], CFG = { methods: {}, username: "" }, orders = [];
let activeFilter = "all", sortMode = "asc", pollTimer = null, curOrder = null, sel = null;
let favs = [];
try { favs = JSON.parse(localStorage.getItem("ag_favs") || "[]"); } catch (e) {}

const $ = (id) => document.getElementById(id);
const fmtUzs = (n) => Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " so'm";
const icon = (g) => ({ usernames: "@", numbers: "📱" }[g.kind] || "🎁");
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const alertMsg = (m) => (tg && tg.showAlert ? tg.showAlert(m) : alert(m));
const ask = (m, cb) => (tg && tg.showConfirm ? tg.showConfirm(m, (ok) => ok && cb()) : confirm(m) && cb());

function toast(msg) {
  const d = document.createElement("div");
  d.textContent = msg;
  d.style.cssText = "position:fixed;left:50%;bottom:96px;transform:translateX(-50%);background:#17263a;color:#fff;" +
    "padding:10px 16px;border-radius:12px;font-size:13px;z-index:200;border:1px solid rgba(255,255,255,.12)";
  document.body.appendChild(d);
  setTimeout(() => d.remove(), 1800);
}

function copy(text) {
  if (navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
  toast("Nusxalandi ✓");
}

async function api(path, data) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ initData: tg ? tg.initData : "", ...data }),
  });
  if (res.status === 401) throw new Error("Saytni bot ichidan oching");
  let out = {};
  try { out = await res.json(); } catch (e) {}
  if (!res.ok) throw new Error(out.error || "Xato");
  return out;
}

async function loadData(silent) {
  try {
    const d = await api("api/data");
    GIFTS = d.items.map((g) => ({ ...g, num: "" }));
    PRODUCTS = d.products;
    CFG = { methods: d.methods, username: d.username };
    orders = d.orders;
    $("refCount").textContent = d.invited;
    $("activeFriends").textContent = d.active;
    const uid = tg && tg.initDataUnsafe && tg.initDataUnsafe.user ? tg.initDataUnsafe.user.id : "";
    $("refLinkBox").textContent = `https://t.me/${d.bot}?start=ref_${uid}`;
    renderGifts();
    renderOrders();
    renderServices();
  } catch (e) {
    if (!silent) {
      $("giftsGrid").innerHTML = `<div class="empty" style="grid-column:1/-1;">⚠️ ${esc(e.message)}</div>`;
    }
  }
}

function initUser() {
  const user = tg && tg.initDataUnsafe && tg.initDataUnsafe.user;
  const name = user ? [user.first_name, user.last_name].filter(Boolean).join(" ") : "Foydalanuvchi";
  $("profileName").textContent = name;
  $("profileId").textContent = `Telegram ID: ${user ? user.id : "Aniqlanmadi"}`;
}

function setFilter(f, el) {
  activeFilter = f;
  document.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  if (el) el.classList.add("active");
  renderGifts();
}

function cycleSort() { sortMode = sortMode === "asc" ? "desc" : "asc"; renderGifts(); }

function toggleFav(id, ev) {
  ev.stopPropagation();
  favs = favs.includes(id) ? favs.filter((x) => x !== id) : [...favs, id];
  try { localStorage.setItem("ag_favs", JSON.stringify(favs)); } catch (e) {}
  renderGifts();
}

function renderGifts() {
  const q = ($("searchInput").value || "").trim().toLowerCase();
  const list = GIFTS.filter((g) => {
    if (activeFilter === "fav" && !favs.includes(g.id)) return false;
    if (["gifts", "usernames", "numbers"].includes(activeFilter) && g.kind !== activeFilter) return false;
    if (q && !g.name.toLowerCase().includes(q)) return false;
    return true;
  });
  list.sort((a, b) => (sortMode === "asc" ? a.dayUzs - b.dayUzs : b.dayUzs - a.dayUzs));
  const grid = $("giftsGrid");
  if (!list.length) {
    grid.innerHTML = `<div class="empty" style="grid-column:1/-1;">Hozircha giftlar topilmadi.</div>`;
    return;
  }
  grid.innerHTML = list.map((g) => `
    <div class="gift-card" onclick="openGift('${g.id}')">
      <div class="gift-art">
        <div class="status-pill"><span class="dot-free"></span><span>Bo'sh</span></div>
        <button class="fav-btn" onclick="toggleFav('${g.id}', event)">${favs.includes(g.id) ? "♥" : "♡"}</button>
        ${g.img ? `<img src="${esc(g.img)}" alt="" onerror="this.outerHTML='${icon(g)}'" />` : icon(g)}
      </div>
      <div class="gift-body">
        <div>
          <div class="gift-kicker">COLLECTIBLE GIFT</div>
          <div class="gift-name">${esc(g.name)}</div>
        </div>
        <div class="gift-foot">
          <div><span class="price-val">${fmtUzs(g.dayUzs).replace(" so'm", "")}</span> <span class="price-unit">so'm / kun</span></div>
          <button class="go-btn">↗</button>
        </div>
      </div>
    </div>`).join("");
}

// ----- umumiy oyna
function openSheet(title, html) {
  $("sTitle").textContent = title;
  $("sBody").innerHTML = html;
  $("sheet").classList.add("open");
}
function closeSheet() { stopPoll(); $("sheet").classList.remove("open"); loadData(true); }
function stopPoll() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

// ----- ijaralarim
function orderActions(o) {
  if (o.status === "waiting_payment") {
    return `<div class="act-row">
      <button class="btn-primary" onclick="resumePay(${o.id})">💳 To'lash</button>
      <button class="btn-secondary" onclick="cancelOrder(${o.id})">Bekor qilish</button></div>`;
  }
  if (o.status === "waiting_link") {
    return `<div class="note">fragment.com → «Connect TON» havolasini kiriting:</div>
      <input id="lnk${o.id}" class="fld" placeholder="https://fragment.com/... yoki tc://..." />
      <div class="act-row"><button class="btn-primary" onclick="sendLink(${o.id})">🔗 Ulash</button></div>`;
  }
  return "";
}

function renderOrders() {
  const box = $("myOrdersList");
  if (!orders.length) { box.innerHTML = `<div class="empty">Hali buyurtma yo'q.</div>`; return; }
  box.innerHTML = orders.map((o) => {
    const meta = o.kind === "shop" ? `${esc(o.target)}` : (o.plan === "monthly" ? "Oylik obuna" : `${o.days} kun`);
    const until = o.ends && o.status === "active" ? ` • ${new Date(o.ends * 1000).toLocaleString("ru-RU")} gacha` : "";
    return `<div class="tier-item" style="display:block">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <div>
          <div style="font-weight:700;font-size:13px;">${o.kind === "shop" ? "🛍" : "🎁"} ${esc(o.name)}</div>
          <div style="font-size:11px;color:var(--muted);">#${o.id} • ${meta} • ${fmtUzs(o.price)}${until}</div>
        </div>
        <div class="tier-pill">${esc(o.label)}</div>
      </div>${orderActions(o)}</div>`;
  }).join("");
}

function resumePay(id) { const o = orders.find((x) => x.id === id); if (o) openPay(o); }

function cancelOrder(id) {
  ask("Buyurtmani bekor qilasizmi?", async () => {
    try { await api("api/cancel", { oid: id }); await loadData(true); } catch (e) { alertMsg(e.message); }
  });
}

async function sendLink(id) {
  const v = ($("lnk" + id).value || "").trim();
  if (!v) return alertMsg("Havolani kiriting");
  try {
    await api("api/link", { oid: id, link: v });
    toast("🎉 Gift profilingizga ulandi!");
    await loadData(true);
  } catch (e) { alertMsg(e.message); }
}

function switchTab(tab) {
  ["shop", "rentals", "services", "bonus", "profile"].forEach((t) => {
    $("tab-" + t).style.display = t === tab ? "block" : "none";
    $("nav-" + t).classList.toggle("active", t === tab);
  });
  if (tab === "rentals") loadData(true);
}

function copyRef() { copy($("refLinkBox").textContent); }

function shareRef() {
  const txt = $("refLinkBox").textContent;
  if (tg && tg.openTelegramLink) {
    tg.openTelegramLink(`https://t.me/share/url?url=${encodeURIComponent(txt)}&text=${encodeURIComponent("Telegram giftlarni ijaraga oling!")}`);
  } else copyRef();
}

function openHow() {
  alertMsg("1. Gift yoki xizmatni tanlang\n2. TON, Stars yoki karta bilan to'lang (TON va Stars avtomatik tasdiqlanadi)\n3. Gift uchun «Ijaralarim»da fragment.com «Connect TON» havolasini yuboring.");
}

setInterval(() => {
  if ($("tab-rentals").style.display !== "none" && !$("sheet").classList.contains("open")) loadData(true);
}, 15000);
