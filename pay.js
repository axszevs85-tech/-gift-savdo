// ===== 2-qism: buyurtma yaratish, xizmatlar va to'lov =====

// ----- gift ijarasi
function openGift(id) {
  const g = GIFTS.find((x) => x.id === id);
  if (!g) return;
  const days = Object.keys(g.quotes).map(Number);
  sel = { g, days: days[0] };
  openSheet(g.name, `
    <div class="note" style="margin-top:4px">Holati: Bo'sh • Ijaraga olish mumkin</div>
    <div class="dur-grid" id="durGrid">${days.map((d, i) =>
      `<button class="dur-btn ${i === 0 ? "active" : ""}" onclick="pickDur(${d}, this)">${d} kun</button>`).join("")}</div>
    <div class="summary-box">
      <div class="summary-row"><span>Muddat</span><b id="mDays"></b></div>
      <div class="summary-row"><span>Kunlik narx</span><b id="mPer"></b></div>
      <div class="summary-row"><span>Jami</span><b id="mTotal" style="color:#58aeff;"></b></div>
    </div>
    <input id="promoIn" class="fld" placeholder="Promokod (ixtiyoriy)" autocapitalize="characters" />
    <button id="goBtn" class="btn-primary" style="width:100%;padding:13px;margin-top:12px" onclick="submitOrder()">To'lovga o'tish</button>`);
  updateSummary();
}

function pickDur(d, el) {
  sel.days = d;
  document.querySelectorAll(".dur-btn").forEach((b) => b.classList.remove("active"));
  el.classList.add("active");
  updateSummary();
}

function updateSummary() {
  $("mDays").textContent = sel.days === 30 ? "30 kun (oylik)" : `${sel.days} kun`;
  $("mPer").textContent = fmtUzs(sel.g.dayUzs);
  $("mTotal").textContent = fmtUzs(sel.g.quotes[sel.days]);
}

async function submitOrder() {
  const btn = $("goBtn");
  btn.disabled = true;
  try {
    const r = await api("api/order", { id: sel.g.id, days: sel.days, promo: ($("promoIn").value || "").trim() });
    openPay(r.order);
  } catch (e) { alertMsg(e.message); btn.disabled = false; }
}

// ----- Stars / Premium
function renderServices() {
  const card = (p) => `<div class="prod" onclick="openProduct('${p.id}')">
      <div class="pi">${p.type === "stars" ? "⭐" : "💎"}</div>
      <div class="pt">${esc(p.title)}</div><div class="pp">${fmtUzs(p.price)}</div></div>`;
  $("starsGrid").innerHTML = PRODUCTS.filter((p) => p.type === "stars").map(card).join("");
  $("premGrid").innerHTML = PRODUCTS.filter((p) => p.type === "premium").map(card).join("");
}

function openProduct(pid) {
  const p = PRODUCTS.find((x) => x.id === pid);
  if (!p) return;
  const note = p.type === "premium"
    ? "Akkauntda hozir faol Premium bo'lmasligi kerak."
    : "Stars shu akkauntga yuboriladi.";
  openSheet(p.title, `
    <div class="summary-box"><div class="summary-row"><span>Narx</span><b style="color:#58aeff;">${fmtUzs(p.price)}</b></div></div>
    <input id="tgtIn" class="fld" placeholder="Qaysi @username ga?" value="${CFG.username ? "@" + esc(CFG.username) : ""}" />
    <div class="note">${note}</div>
    <input id="promoIn" class="fld" placeholder="Promokod (ixtiyoriy)" autocapitalize="characters" />
    <button id="goBtn" class="btn-primary" style="width:100%;padding:13px;margin-top:12px" onclick="submitProduct('${p.id}')">To'lovga o'tish</button>`);
}

async function submitProduct(pid) {
  const btn = $("goBtn");
  btn.disabled = true;
  try {
    const r = await api("api/shop", { product: pid, target: $("tgtIn").value, promo: ($("promoIn").value || "").trim() });
    openPay(r.order);
  } catch (e) { alertMsg(e.message); btn.disabled = false; }
}

// ----- to'lov
const pm = (m, ico, t, s) => `<button class="pm" onclick="payWith('${m}')"><span class="ico2">${ico}</span><span>${t}<small>${s}</small></span></button>`;

function summaryBox(o) {
  const what = o.kind === "shop"
    ? `<div class="summary-row"><span>Kimga</span><b>${esc(o.target)}</b></div>`
    : `<div class="summary-row"><span>Muddat</span><b>${o.plan === "monthly" ? "30 kun (oylik)" : o.days + " kun"}</b></div>`;
  const promo = o.promo ? `<div class="summary-row"><span>Promokod</span><b>${esc(o.promo)}</b></div>` : "";
  return `<div class="summary-box">
    <div class="summary-row"><span>${o.kind === "shop" ? "Mahsulot" : "Gift"}</span><b>${esc(o.name)}</b></div>
    ${what}${promo}
    <div class="summary-row"><span>Jami</span><b style="color:#58aeff;">${fmtUzs(o.price)}</b></div></div>`;
}

function openPay(o) {
  curOrder = o;
  const m = CFG.methods || {};
  openSheet(`Buyurtma #${o.id}`, `${summaryBox(o)}
    <div class="note">To'lov usulini tanlang:</div>
    ${m.ton ? pm("ton", "💎", "TON", "Avtomatik tasdiqlanadi") : ""}
    ${m.stars ? pm("stars", "⭐", "Telegram Stars", "Avtomatik tasdiqlanadi") : ""}
    ${m.card ? pm("card", "💳", "Karta (so'm)", "Chek yuborasiz, admin tasdiqlaydi") : ""}`);
}

async function payWith(method) {
  try {
    const r = await api("api/pay", { oid: curOrder.id, method });
    if (method === "card") stepCard(r);
    else if (method === "ton") stepTon(r);
    else stepStars(r);
  } catch (e) { alertMsg(e.message); }
}

const row = (label, val) => `<div class="copy-row"><div><small>${label}</small>${esc(val)}</div>
  <button onclick="copy(${JSON.stringify(String(val)).replace(/"/g, "&quot;")})">Nusxa</button></div>`;

function stepCard(r) {
  $("sTitle").textContent = "💳 Karta orqali to'lov";
  $("sBody").innerHTML = `${summaryBox(curOrder)}
    ${row("Karta", r.card.replace(/^Karta:\s*/i, ""))}
    ${row("Summa (so'm)", String(r.amount))}
    <div class="note">Shu summani o'tkazing, so'ng chek rasmini yuboring.</div>
    <input type="file" id="rcpt" accept="image/*" style="display:none" onchange="uploadReceipt()" />
    <button class="btn-primary" style="width:100%;padding:13px;margin-top:12px" onclick="$('rcpt').click()">📸 Chek rasmini yuborish</button>`;
}

function toJpeg(file) {
  return new Promise((res, rej) => {
    const img = new Image(), url = URL.createObjectURL(file);
    img.onload = () => {
      const k = Math.min(1, 1400 / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      res(c.toDataURL("image/jpeg", 0.82));
    };
    img.onerror = () => rej(new Error("Rasm o'qilmadi"));
    img.src = url;
  });
}

async function uploadReceipt() {
  const f = $("rcpt").files[0];
  if (!f) return;
  try {
    toast("Yuborilmoqda...");
    await api("api/receipt", { oid: curOrder.id, image: await toJpeg(f) });
    done("📨 Chek yuborildi.<br>Admin tasdiqlagach, sizga bot orqali xabar keladi.");
  } catch (e) { alertMsg(e.message); }
}

function stepTon(r) {
  $("sTitle").textContent = "💎 TON orqali to'lov";
  $("sBody").innerHTML = `${summaryBox(curOrder)}
    ${row("Hamyon manzili", r.address)}
    ${row("Summa (TON)", r.amount)}
    ${row("Izoh (comment) — majburiy", r.comment)}
    <div class="note">⚠️ Izohni aynan yozing, aks holda to'lov avtomatik topilmaydi. Summa kam bo'lmasin.</div>
    <button class="btn-primary" style="width:100%;padding:13px;margin-top:12px"
      onclick="tg ? tg.openLink(${JSON.stringify(r.tonkeeper).replace(/"/g, "&quot;")}) : window.open(${JSON.stringify(r.tonkeeper).replace(/"/g, "&quot;")})">👛 Hamyonda ochish (Tonkeeper)</button>
    <a class="btn-secondary" style="display:block;text-align:center;text-decoration:none;margin-top:8px"
      href="${esc(r.link)}">ton:// havola bilan ochish</a>
    <div id="waitTxt" class="big">⏳ To'lov kutilmoqda...</div>`;
  startPoll(curOrder.id);
}

function stepStars(r) {
  $("sTitle").textContent = "⭐ Telegram Stars";
  $("sBody").innerHTML = `${summaryBox(curOrder)}
    <div class="big">Jami: <b>${r.stars} ⭐</b></div>
    <button class="btn-primary" style="width:100%;padding:13px" onclick='openInvoice(${JSON.stringify(r.invoice)})'>⭐ Stars bilan to'lash</button>
    <div id="waitTxt" class="big"></div>`;
  openInvoice(r.invoice);
}

function openInvoice(link) {
  if (!tg || !tg.openInvoice) return alertMsg("Stars to'lovi faqat Telegram ichida ishlaydi");
  tg.openInvoice(link, (st) => {
    if (st === "paid") { $("waitTxt").textContent = "⏳ Tasdiqlanmoqda..."; startPoll(curOrder.id); }
    else if (st === "failed") alertMsg("To'lov amalga oshmadi");
  });
}

function startPoll(oid) {
  stopPoll();
  let n = 0;
  pollTimer = setInterval(async () => {
    try {
      const r = await api("api/status", { oid });
      if (r.order.status !== "waiting_payment") { stopPoll(); paidScreen(r.order); }
      else if (++n > 360) stopPoll();
    } catch (e) {}
  }, 5000);
}

function paidScreen(o) {
  const next = o.kind === "shop"
    ? "Buyurtmangiz bajarilmoqda, tugagach bot xabar beradi."
    : "Gift tayyorlanmoqda. Tayyor bo'lgach «Ijaralarim» bo'limida fragment.com «Connect TON» havolasini yuborasiz.";
  done(`✅ <b>To'lov qabul qilindi!</b><br>${next}`);
}

function done(html) {
  stopPoll();
  $("sTitle").textContent = "Tayyor";
  $("sBody").innerHTML = `<div class="big">${html}</div>
    <button class="btn-primary" style="width:100%;padding:13px;margin-top:8px"
      onclick="closeSheet();switchTab('rentals')">📦 Ijaralarimga o'tish</button>`;
}

// ----- ishga tushirish
initUser();
loadData();
setTimeout(() => $("splash").classList.add("hide"), 900);
                                                                                         
