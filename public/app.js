"use strict";
/* Giao diện TechShop. Mọi dữ liệu và quy tắc nghiệp vụ nằm ở máy chủ; file này chỉ hiển thị và gửi yêu cầu. */
const $ = id => document.getElementById(id);
const money = n => Math.round(n).toLocaleString("vi-VN") + " ₫";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const VNTZ = { timeZone: "Asia/Ho_Chi_Minh" };
const dmy = t => new Date(t).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", ...VNTZ });
const day = t => new Date(t).toLocaleDateString("vi-VN", VNTZ);
const when = t => new Date(t).toLocaleString("vi-VN", VNTZ);
const STEPS = ["Đã đặt hàng", "Đã xác nhận đơn", "Đang chuẩn bị hàng", "Đang giao hàng", "Giao thành công"];
const RSTEPS = ["Đã gửi yêu cầu", "Đã duyệt yêu cầu", "Đã nhận lại hàng", "Đã hoàn tiền"];

let CFG = null, session = null, prods = [], cart = emptyCart(), admin = false, applied = "", payCode = "", quote = null, buyNow = false;
let cat = "Tất cả", curId = 0, curV = 0, lastId = "", navSeq = 0;
let orderList = [], ordersMore = false, openOrder = null, editing = "", pendHand = "", retForm = "", shipForm = "", retImgs = [];
let acTab = "", rvForm = "", fromAcct = false;
let payTouched = {};
let regPendingUsername = "", regPendingEmail = "";
function emptyCart() { return { lines: [], gifts: [], giftShort: [], count: 0, selectedCount: 0, subtotal: 0, shipping: 0, freeShipFrom: 5000000 } }
const isAdmin = () => !!session && session.role === "admin";

/* ===== Gọi máy chủ ===== */
async function api(method, url, body) {
  let res, data;
  try {
    res = await fetch(url, { method, credentials: "same-origin", headers: { "X-TechShop": "1", ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
    data = await res.json()
  }
  catch (e) { throw Object.assign(new Error("Không kết nối được máy chủ. Vui lòng kiểm tra mạng và thử lại."), { status: 0, data: {} }) }
  if (!res.ok) {
    const err = Object.assign(new Error(data.error || "Có lỗi xảy ra. Vui lòng thử lại."), { status: res.status, data });
    if (res.status === 401 && session && !url.startsWith("/api/auth/")) { resetSession(); show("vLogin"); showErr("loginErr", err.message); err.handled = true }
    throw err
  }
  return data
}
const showErr = (id, t) => { const el = $(id); if (el) { el.textContent = t; el.hidden = false } else alert(t) };
const report = e => { if (!e.handled) alert(e.message) };
const busy = new Set();
/* Bắt sự kiện đăng xuất bằng delegation để nút vẫn hoạt động kể cả khi được di chuyển trong DOM. */
document.addEventListener("click", e => {
  const btn = e.target.closest("#pfLogout");
  if (!btn) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  once("logout", async () => {
    btn.disabled = true;
    try {
      await api("POST", "/api/auth/logout");
      resetSession();
      show("vLogin");
    } finally {
      btn.disabled = false;
    }
  }, err => alert("Đăng xuất chưa thành công: " + err.message));
}, true);

/* Chạy một thao tác, chặn bấm lặp khi yêu cầu trước chưa xong. */
async function once(key, fn, onError = report) {
  if (busy.has(key)) return; busy.add(key);
  try { await fn() } catch (e) { if (!e.handled) onError(e); if (!(e instanceof Error) || e.status === undefined) console.error(e) }
  finally { busy.delete(key) }
}

/* ===== Điều hướng ===== */
const views = ["vLogin", "vReg", "vShop", "vBuilder", "vCart", "vPay", "vDone", "vOrders", "vDetail", "vOdt", "vAcct", "vProf", "vForgot"];
function show(v) {
  navSeq++; closeModal(); sg.hidden = true; hidePw(); $("netErr").hidden = true; views.forEach(x => $(x).hidden = x !== v);
  const inn = !!session && !["vLogin", "vReg", "vForgot"].includes(v);
  const guest = !session;
  $("guestLoginBtn").hidden = !guest; $("guestRegBtn").hidden = !guest;
  $("acctBtn").hidden = $("cartBtn").hidden = $("hello").hidden = !inn;
  $("ordBtn").hidden = $("logout").hidden = !inn;
  $("adminToggle").hidden = !(inn && isAdmin());
  if (session) $("hello").textContent = "Xin chào, " + (session.fullName || session.name);
  $("q").hidden = v !== "vShop";
  const nav = document.querySelector(".main-nav"); if (nav) nav.hidden = !(v === "vShop" || v === "vBuilder");
  scrollTo(0, 0)
}
function setNotif(n) { $("acctBtn").textContent = n ? "Tài khoản 🔔" + n : "Tài khoản" }
async function refreshNotif() { if (!session) return; try { const d = await api("GET", "/api/me"); if (d.user) { session = d.user; setNotif(d.notifications) } else { resetSession(); show("vLogin") } } catch (e) { } }
function updCount() { $("count").textContent = cart.count }
async function loadProducts() { prods = (await api("GET", "/api/products")).products }
async function loadCart() { cart = await api("GET", "/api/cart"); updCount() }

function resetSession() {
  session = null; admin = false; cart = emptyCart(); applied = ""; payCode = ""; quote = null; prods = []; orderList = []; openOrder = null; editing = pendHand = retForm = shipForm = rvForm = acTab = ""; retImgs = []; cat = "Tất cả"; fl = newF(); payTouched = {};
  ["cn", "cp", "ca", "cc", "lu", "lp", "q", "fpContact", "fpOtp", "fpNew", "fpNew2"].forEach(i => $(i).value = ""); $("codeMsg").textContent = ""; $("adminToggle").textContent = "Chế độ quản trị: Tắt";
  ["ordList", "acList", "odtBody", "payItems", "items"].forEach(i => $(i).innerHTML = ""); updCount(); setNotif(0)
}
async function enter(user) { session = user; await loadCart(); await goShop(); refreshNotif() }

/* ===== Đăng nhập / đăng ký ===== */
$("toReg").onclick = $("guestRegBtn").onclick = () => { $("loginErr").hidden = true; show("vReg") };
$("toLogin").onclick = $("bReg").onclick = $("guestLoginBtn").onclick = () => { $("regErr").hidden = true; show("vLogin") };
$("doLogin").onclick = () => once("login", async () => {
  const d = await api("POST", "/api/auth/login", { username: $("lu").value, password: $("lp").value });
  $("loginErr").hidden = true; $("lp").value = ""; await enter(d.user)
},
  e => { if (e.data && e.data.wrongPassword) { $("lp").value = ""; $("lp").focus() } showErr("loginErr", e.message) });
$("lu").onkeydown = $("lp").onkeydown = e => { if (e.key === "Enter") $("doLogin").click() };
async function requestRegisterOtp() {
  const payload = {
    username: $("ru").value.trim(),
    phone: $("rphone").value.trim(),
    email: $("remail").value.trim(),
    password: $("rp").value,
    password2: $("rp2").value
  };
  const d = await api("POST", "/api/auth/register/send", payload);
  regPendingUsername = payload.username.toLowerCase();
  regPendingEmail = payload.email.toLowerCase();
  $("regOtpEmail").textContent = d.masked;
  $("regFields").hidden = true;
  $("regOtp").hidden = false;
  $("regCode").value = "";
  $("verifyReg").disabled = true;
  $("regErr").hidden = true;
  const resend = $("resendReg");
  resend.disabled = true;
  let seconds = Number(d.resendIn || 30);
  resend.textContent = `Gửi lại mã OTP (${seconds}s)`;
  const countdown = () => {
    if ($("regOtp").hidden) return;
    if (seconds <= 0) { resend.disabled = false; resend.textContent = "Gửi lại mã OTP"; return; }
    resend.textContent = `Gửi lại mã OTP (${seconds}s)`;
    seconds -= 1;
    setTimeout(countdown, 1000);
  };
  setTimeout(countdown, 1000);
  $("regCode").focus();
}
$("doReg").onclick = () => once("regSend", requestRegisterOtp,
  e => showErr("regErr", e.message));
$("resendReg").onclick = () => once("regResend", requestRegisterOtp,
  e => showErr("regErr", e.message));
$("verifyReg").onclick = () => once("regVerify", async () => {
  const d = await api("POST", "/api/auth/register/verify", {
    username: regPendingUsername, email: regPendingEmail, code: $("regCode").value.trim()
  });
  $("regErr").hidden = true;
  ["ru", "rphone", "remail", "rp", "rp2", "regCode"].forEach(i => $(i).value = "");
  $("regFields").hidden = false;
  $("regOtp").hidden = true;
  regPendingUsername = regPendingEmail = "";
  await enter(d.user);
}, e => showErr("regErr", e.message));
$("regCode").addEventListener("input", () => {
  $("regCode").value = $("regCode").value.replace(/\D/g, "").slice(0, 6);
  $("verifyReg").disabled = !/^\d{6}$/.test($("regCode").value);
});
$("regCode").onkeydown = e => { if (e.key === "Enter" && !$("verifyReg").disabled) $("verifyReg").click() };
$("editReg").onclick = () => {
  $("regOtp").hidden = true;
  $("regFields").hidden = false;
  $("regErr").hidden = true;
  $("regCode").value = "";
  $("verifyReg").disabled = true;
};
$("logout").onclick = () => once("logout", async () => { await api("POST", "/api/auth/logout"); resetSession(); show("vLogin") });

/* ===== Tìm kiếm thông minh: bỏ qua hoa/thường, dấu, khoảng trắng; gợi ý khi gõ sai nhẹ ===== */
const fold = s => String(s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D");
const sq = s => fold(s).toLowerCase().replace(/[^a-z0-9]/g, "");
const toks = s => fold(s).replace(/([a-z])([A-Z])/g, "$1 $2").replace(/([a-zA-Z])(\d)/g, "$1 $2").replace(/(\d)([a-zA-Z])/g, "$1 $2").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
const SYN = [[/^PC$/i, "may tinh ban desktop pc gaming may bo"], [/^CPU$/i, "cpu vi xu ly bo xu ly processor chip"], [/^Card đồ họa$/i, "vga gpu card do hoa graphics rtx radeon"], [/^Mainboard$/i, "mainboard bo mach chu mobo main"], [/^RAM$/i, "ram bo nho memory ddr"], [/^Ổ cứng$/i, "o cung ssd hdd nvme storage"], [/^Màn hình$/i, "man hinh monitor display"], [/^Nguồn - Case - Tản$/i, "nguon psu case vo may tan nhiet cooler"], [/^Gaming Gear$/i, "gaming gear phu kien"], [/tai nghe|headset/i, "tai nghe headphone headset"], [/chuột|mouse/i, "chuot mouse"], [/bàn phím|keyboard/i, "ban phim keyboard"]];
const hay = x => { const t = x.n + " " + x.c + " " + (x.sp || ""); return t + " " + SYN.filter(([r]) => r.test(x.n) || r.test(x.c)).map(([, w]) => w).join(" ") };
function smatch(x, q) { if (!q) return true; const H = sq(hay(x)), Q = sq(q); if (Q && H.includes(Q)) return true; const T = toks(q); return T.length > 0 && T.every(t => H.includes(t)) }
function lev(a, b) { const m = a.length, n = b.length, d = Array.from({ length: m + 1 }, (_, i) => [i]); for (let j = 1; j <= n; j++)d[0][j] = j; for (let i = 1; i <= m; i++)for (let j = 1; j <= n; j++)d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); return d[m][n] }
function fuzzy(x, q) { const W = fold(hay(x)).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean), T = toks(q); return T.length > 0 && T.every(t => { const k = t.length < 4 ? 0 : t.length < 8 ? 1 : 2; return W.some(w => w.includes(t) || lev(t, w) <= k || (w.length > t.length && lev(t, w.slice(0, t.length)) <= k)) }) }

/* ===== Bộ lọc kiểu Thế Giới Di Động (mở bằng nút Lọc, theo từng danh mục) ===== */
const newF = () => ({ brand: new Set(), price: "", attrs: {} });
const cloneF = s => ({ brand: new Set(s.brand), price: s.price, attrs: Object.fromEntries(Object.entries(s.attrs).map(([k, v]) => [k, new Set(v)])) });
let fl = newF(), dr = null;
const sp = x => x.specs || {};
const uc = { gaming: "Gaming", office: "Văn phòng", creator: "Đồ họa / Workstation", storage: "Lưu trữ" };
const txt = x => x.n + " " + (x.sp || "");
const rx = (re, f = m => m[0]) => x => { const m = re.exec(txt(x)); return m ? f(m) : null };
const KNOWN = ["Intel", "AMD", "NVIDIA", "ASUS", "MSI", "Gigabyte", "ASRock", "Biostar", "Corsair", "Kingston", "Samsung", "Crucial", "G.Skill", "TeamGroup", "Lexar", "WD", "Seagate", "Acer", "LG", "Dell", "AOC", "ViewSonic", "Cooler Master", "NZXT", "Deepcool", "Thermalright", "Lian Li", "Xigmatek", "Logitech", "Razer", "SteelSeries", "HyperX", "Akko", "DareU", "E-Dra", "Zotac", "Sapphire", "Palit", "Colorful"];
const brandOf = x => x.brand || KNOWN.find(b => new RegExp("(^|[^A-Za-z])" + b.replace(/\./g, "\\.") + "([^A-Za-z]|$)", "i").test(x.n)) || "";
const tier = a => a.map((v, i) => {
  const m = n => n < 1 ? n * 1000 + " nghìn" : String(n).replace(".", ",") + " triệu";
  return i === 0 ? [0, a[0] * 1e6, "Dưới " + m(a[0])] : [a[i - 1] * 1e6, a[i] * 1e6, "Từ " + m(a[i - 1]) + " - " + m(a[i])]
}).concat([[a[a.length - 1] * 1e6, 1e12, "Trên " + (a[a.length - 1] < 1 ? a[a.length - 1] * 1000 + " nghìn" : a[a.length - 1] + " triệu")]]);
const PRICE = { "PC": tier([15, 25, 40]), "CPU": tier([3, 6, 10]), "Card đồ họa": tier([8, 15, 25]), "Mainboard": tier([3, 5, 8]), "RAM": tier([1, 2, 4]), "Ổ cứng": tier([1, 2, 4]), "Màn hình": tier([3, 6, 10]), "Nguồn - Case - Tản": tier([1, 2, 4]), "Gaming Gear": tier([0.5, 1, 2]) };
const gb = n => n >= 1000 ? n / 1000 + " TB" : n + " GB";
const U = { k: "use", label: "Nhu cầu sử dụng", get: x => uc[sp(x).use_case] };
const SOCK = { k: "socket", label: "Socket", get: x => sp(x).socket };
const MEM = { k: "mem", label: "Chuẩn RAM", get: x => sp(x).memory_type };
const FILTER_DEFS = {
  "PC": [U, { k: "plat", label: "Nền tảng CPU", get: rx(/Ryzen|Core/i, m => /Ryzen/i.test(m[0]) ? "AMD" : "Intel") },
    { k: "cpu", label: "Dòng CPU", get: rx(/Ryzen [3579]|Core Ultra [579]|Core i[3579]/i) },
    { k: "ram", label: "RAM", get: rx(/RAM (\d+)\s?GB/i, m => m[1] + " GB") },
    { k: "gpu", label: "Card đồ họa", get: rx(/(RTX|GTX|RX|Arc)\s?\d{3,4}/i, m => m[0].replace(/\s+/g, " ").toUpperCase()) }],
  "CPU": [SOCK, U, { k: "core", label: "Số nhân", get: rx(/(\d+)\s?(nhân|cores?)/i, m => m[1] + " nhân") }],
  "Card đồ họa": [{ k: "maker", label: "Hãng chip đồ họa", get: x => /RTX|GTX/i.test(txt(x)) ? "NVIDIA GeForce" : /\bRX\b/i.test(txt(x)) ? "AMD Radeon" : /Arc/i.test(txt(x)) ? "Intel Arc" : null },
    { k: "vram", label: "Bộ nhớ VGA", get: x => sp(x).gpu_memory_gb ? sp(x).gpu_memory_gb + " GB" : null }, U],
  "Mainboard": [SOCK, MEM, { k: "ff", label: "Kích thước", get: x => sp(x).form_factor }],
  "RAM": [MEM, { k: "cap", label: "Dung lượng", get: x => sp(x).capacity_gb ? sp(x).capacity_gb + " GB" : null }, { k: "bus", label: "Tốc độ (Bus)", get: rx(/(\d{4,5})\s?MHz/i, m => m[1] + " MHz") }],
  "Ổ cứng": [{ k: "if", label: "Chuẩn giao tiếp", get: x => sp(x).interface }, { k: "cap", label: "Dung lượng", get: x => sp(x).capacity_gb ? gb(sp(x).capacity_gb) : null }],
  "Màn hình": [{ k: "size", label: "Kích thước màn hình", get: x => sp(x).capacity_gb ? sp(x).capacity_gb + " inch" : null }, U,
    { k: "hz", label: "Tần số quét", get: rx(/(\d{2,3})\s?Hz/i, m => m[1] + " Hz") },
    { k: "panel", label: "Tấm nền", get: rx(/\b(IPS|VA|TN|OLED)\b/i, m => m[1].toUpperCase()) },
    { k: "res", label: "Độ phân giải", get: rx(/4K|UHD|2K|QHD|Full HD|FHD/i, m => /4k|uhd/i.test(m[0]) ? "4K" : /2k|qhd/i.test(m[0]) ? "2K (QHD)" : "Full HD") }],
  "Nguồn - Case - Tản": [{ k: "type", label: "Loại sản phẩm", get: x => sp(x).wattage > 0 ? "Nguồn (PSU)" : sp(x).supported_form_factors ? "Vỏ case" : sp(x).interface === "CPU Cooler" ? "Tản nhiệt CPU" : null },
    { k: "watt", label: "Công suất nguồn", get: x => sp(x).wattage ? sp(x).wattage + " W" : null }],
  "Gaming Gear": [{ k: "type", label: "Loại sản phẩm", get: x => { const t = txt(x); return /phím|keyboard/i.test(t) ? "Bàn phím" : /chuột|mouse/i.test(t) ? "Chuột" : /tai nghe|headset/i.test(t) ? "Tai nghe" : /ghế/i.test(t) ? "Ghế gaming" : null } }]
};
const BRAND_INFO = {
  ASUS: "ASUS là thương hiệu công nghệ Đài Loan, nổi tiếng với mainboard, card đồ họa và dòng gaming ROG / TUF.",
  MSI: "MSI là thương hiệu Đài Loan chuyên mainboard, card đồ họa và laptop/PC gaming.",
  Gigabyte: "Gigabyte (Đài Loan) nổi tiếng với mainboard, card đồ họa AORUS và linh kiện PC.",
  Intel: "Intel (Mỹ) sản xuất bộ vi xử lý Core, Core Ultra và card đồ họa Arc.",
  AMD: "AMD (Mỹ) sản xuất CPU Ryzen và card đồ họa Radeon, mạnh về hiệu năng trên giá.",
  NVIDIA: "NVIDIA (Mỹ) là hãng chip đồ họa GeForce RTX, dẫn đầu về gaming và AI.",
  Corsair: "Corsair (Mỹ) chuyên RAM, nguồn, case, tản nhiệt và gaming gear cao cấp.",
  Kingston: "Kingston (Mỹ) nổi tiếng với RAM và SSD bền bỉ; dòng gaming là Kingston FURY.",
  Samsung: "Samsung (Hàn Quốc) dẫn đầu về SSD, RAM và màn hình.",
  LG: "LG (Hàn Quốc) nổi tiếng với màn hình IPS, UltraGear cho gaming.",
  Logitech: "Logitech (Thụy Sĩ) chuyên chuột, bàn phím và tai nghe, có dòng Logitech G cho game thủ.",
  Razer: "Razer là thương hiệu gaming gear nổi tiếng với chuột, bàn phím, tai nghe."
};
const isListing = () => !!FILTER_DEFS[cat];
const ranges = () => PRICE[cat] || [];
const optsOf = d => [...new Set(prods.filter(x => x.c === cat).flatMap(x => [].concat(d.get(x) || [])))].sort((a, b) => String(a).localeCompare(String(b), "vi", { numeric: true }));
const defsWithOpts = () => (FILTER_DEFS[cat] || []).map(d => ({ ...d, opts: optsOf(d) })).filter(d => d.opts.length >= 2);
const brandList = () => [...new Set(prods.filter(x => x.c === cat).map(brandOf).filter(Boolean))].sort((a, b) => a.localeCompare(b, "vi"));
const tg = (set, v) => set.has(v) ? set.delete(v) : set.add(v);
function passF(x, s) {
  if (s.brand.size && !s.brand.has(brandOf(x))) return false;
  if (s.price) { const [lo, hi] = s.price.split("-").map(Number); if (x.p < lo || x.p >= hi) return false }
  for (const [k, set] of Object.entries(s.attrs)) {
    if (!set.size) continue; const d = (FILTER_DEFS[cat] || []).find(d => d.k === k); if (!d) continue;
    if (![].concat(d.get(x) || []).some(v => set.has(v))) return false
  }
  return true
}
function drawFilterBar() {
  document.querySelectorAll(".home-only").forEach(e => e.hidden = cat !== "Tất cả");
  const on = isListing(); $("filterBar").hidden = !on; if (!on) return;
  const bl = brandList();
  $("brandChips").innerHTML = bl.length >= 2 ? bl.map(b => `<button class="chip" data-b="${esc(b)}" aria-pressed="${fl.brand.has(b)}">${esc(b)}</button>`).join("") : "";
  const tags = [];
  if (fl.price) { const r = ranges().find(r => r[0] + "-" + r[1] === fl.price); if (r) tags.push(["price", "", fl.price, r[2]]) }
  fl.brand.forEach(b => tags.push(["brand", "", b, b]));
  Object.entries(fl.attrs).forEach(([k, set]) => set.forEach(v => tags.push(["attr", k, v, v])));
  $("fCnt").textContent = tags.length; $("fCnt").hidden = !tags.length;
  $("activeFilters").hidden = !tags.length;
  $("activeFilters").innerHTML = tags.map(([t, k, v, l]) => `<button class="chip" data-rm="${t}" data-k="${esc(k)}" data-v="${esc(v)}">${esc(l)} ✕</button>`).join("") + `<button class="link" data-rmall="1">Xóa tất cả</button>`;
  const one = fl.brand.size === 1 ? [...fl.brand][0] : "";
  $("brandAbout").hidden = !(one && BRAND_INFO[one]);
  $("brandAbout").innerHTML = one && BRAND_INFO[one] ? `<b>Thương hiệu ${esc(one)}</b><br>${esc(BRAND_INFO[one])}` : "";
}
$("brandChips").onclick = e => { const b = e.target.closest("[data-b]"); if (b) { tg(fl.brand, b.dataset.b); drawGrid() } };
$("activeFilters").onclick = e => {
  const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
  if (d.rmall) fl = newF(); else if (d.rm === "brand") fl.brand.delete(d.v); else if (d.rm === "price") fl.price = ""; else if (d.rm === "attr") fl.attrs[d.k]?.delete(d.v);
  drawGrid()
};
const chipH = (t, k, v, l, on) => `<button type="button" class="fchip" data-t="${t}" data-k="${esc(k)}" data-v="${esc(v)}" aria-pressed="${on}">${esc(l)}</button>`;
function drawModal() {
  const st = $("fBody").scrollTop, br = brandList();
  let h = br.length >= 2 ? `<h4>Thương hiệu</h4><div class="fgroup">${br.map(b => chipH("brand", "", b, b, dr.brand.has(b))).join("")}</div>` : "";
  h += `<h4>Khoảng giá</h4><div class="fgroup">${ranges().map(([lo, hi, l]) => chipH("price", "", lo + "-" + hi, l, dr.price === lo + "-" + hi)).join("")}</div>`;
  for (const d of defsWithOpts()) h += `<h4>${esc(d.label)}</h4><div class="fgroup">${d.opts.map(o => chipH("attr", d.k, o, o, !!dr.attrs[d.k]?.has(o))).join("")}</div>`;
  $("fBody").innerHTML = h; $("fBody").scrollTop = st;
  $("fApply").textContent = `Xem ${prods.filter(x => x.c === cat && passF(x, dr)).length} kết quả`
}
const closeModal = () => { $("filterModal").hidden = true; document.body.style.overflow = ""; bn.hidden = true };
$("openFilter").onclick = () => { dr = cloneF(fl); $("fBody").scrollTop = 0; drawModal(); $("filterModal").hidden = false; document.body.style.overflow = "hidden" };
$("fClose").onclick = closeModal;
$("filterModal").onclick = e => { if (e.target.id === "filterModal") closeModal() };
$("fClear").onclick = () => { dr = newF(); drawModal() };
$("fApply").onclick = () => { fl = dr; closeModal(); drawGrid() };
$("fBody").onclick = e => {
  const b = e.target.closest(".fchip"); if (!b) return; const { t, k, v } = b.dataset;
  if (t === "brand") tg(dr.brand, v); else if (t === "price") dr.price = dr.price === v ? "" : v; else tg(dr.attrs[k] ??= new Set(), v);
  drawModal()
};

/* ===== Trang chủ ===== */
const IC = { "Tất cả": "🛍️", "PC": "🖥️", "CPU": "🧠", "Card đồ họa": "🎮", "Mainboard": "🧩", "RAM": "💾", "Ổ cứng": "💽", "Màn hình": "📺", "Nguồn - Case - Tản": "🗄️", "Gaming Gear": "🖱️", "♥ Yêu thích": "❤️" };
const cats = () => ["Tất cả", ...CFG.categories, "♥ Yêu thích"];
const stars = r => "★".repeat(Math.round(r)) + "☆".repeat(5 - Math.round(r));
const sold = n => n >= 1000 ? (n / 1000).toFixed(1).replace(".", ",") + "k" : n;
const PRODUCT_IMAGE = {
  "PC": "/assets/products/pc-tower.webp",
  "CPU": "/assets/products/cpu.webp",
  "Card đồ họa": "/assets/products/gpu.webp",
  "Mainboard": "/assets/products/mainboard.webp",
  "RAM": "/assets/products/ram.webp",
  "Ổ cứng": "/assets/products/ssd.webp",
  "Màn hình": "/assets/products/monitor.webp",
  "Nguồn - Case - Tản": "/assets/products/power-supply.webp",
  "Gaming Gear": "/assets/products/gaming-gear.webp"
};
function productFallbackImage(category, name = "", specs = {}) {
  const itemType = specs.interface || "";
  if (category === "Nguồn - Case - Tản") {
    if (itemType === "CPU Cooler" || /^tản nhiệt/i.test(name)) return "/assets/products/cpu-cooler.webp";
    if (/\bcase\b/i.test(itemType) || /\bcase\b/i.test(name)) return "/assets/products/pc-case.webp";
  }
  if (category === "Gaming Gear") {
    const label = `${name} ${specs.model || ""}`;
    if (/\bG502 HERO\b/i.test(label)) return "/assets/products/logitech-g502-hero.webp";
    if (/\bG102\b/i.test(label)) return "/assets/products/logitech-g102.webp";
    if (/\b5075B Plus\b/i.test(label)) return "/assets/products/akko-5075b-plus.webp";
    if (/bàn phím|keyboard/i.test(label)) return "/assets/products/mechanical-keyboard.webp";
  }
  if (category === "Ổ cứng" && /\bHDD\b/i.test(name)) return "/assets/products/hdd.webp";
  return Object.hasOwn(PRODUCT_IMAGE, category) ? PRODUCT_IMAGE[category] : "";
}
const picHtml = x => {
  const src = x.img || productFallbackImage(x.c, x.n, x.specs);
  return src ? `<img src="${esc(src)}" alt="${esc(x.n)}" loading="lazy" decoding="async">` :
    `<div class="dev${x.c === "PC" ? " tower" : " w"}" style="--c:${esc(x.col || "#888")}"></div>`;
};
const stockTxt = x => x.stock > 0 ? (x.stock <= 5 ? `<span style="color:#c62828;font-weight:700">Chỉ còn ${x.stock} sản phẩm</span>` : `Còn ${x.stock} sản phẩm`) : `<strong style="color:#c62828">Hết hàng</strong>`;
const rating = x => (x.rc ? stars(x.r) + " " + x.r : "Chưa có đánh giá") + " · Đã bán " + sold(x.sd);
function drawCats() { $("cats").innerHTML = cats().map(c => `<button class="chip" aria-pressed="${c === cat}" data-c="${esc(c)}"><span>${IC[c] || ""}</span>${esc(c.replace("♥ ", ""))}</button>`).join("") }
function applySort(l, so) {
  if (so === "asc") l.sort((a, b) => a.p - b.p); else if (so === "desc") l.sort((a, b) => b.p - a.p);
  else if (so === "sold") l.sort((a, b) => b.sd - a.sd);
  else if (so === "disc") l.sort((a, b) => (hasDisc(b) ? 1 - b.p / b.o : 0) - (hasDisc(a) ? 1 - a.p / a.o : 0));
  return l
}
function drawGrid() {
  $("adminHint").hidden = $("addBox").hidden = !admin;
  const q = $("q").value.trim(), so = $("sort").value; let fz = false;
  drawFilterBar();
  const inCat = x => cat === "Tất cả" || (cat[0] === "♥" ? x.wish : x.c === cat);
  const ok = x => !isListing() || passF(x, fl);
  let l = prods.filter(x => inCat(x) && smatch(x, q) && ok(x));
  if (!l.length && q) { l = prods.filter(x => inCat(x) && fuzzy(x, q) && ok(x)); fz = l.length > 0 }
  applySort(l, so);
  const title = cat === "Tất cả" ? "Sản phẩm nổi bật" : cat === "PC" ? "Máy tính bộ & PC lắp sẵn" : cat;
  $("resultsHeading").textContent = title;
  $("resultsMeta").textContent = `${l.length} sản phẩm phù hợp · Giá và tồn kho là dữ liệu mẫu của đồ án`;
  $("catalogCount").textContent = `${l.length} sản phẩm`;
  $("grid").innerHTML = l.length ? l.map(x => `<article class="card">
  ${hasDisc(x) ? `<span class="badge">-${Math.round((1 - x.p / x.o) * 100)}%</span>` : ""}
  <button class="heart" data-w="${x.id}" aria-label="Yêu thích">${x.wish ? "♥" : "♡"}</button>
  <div class="pic" data-d="${x.id}" style="cursor:pointer">${picHtml(x)}</div>
  <div class="brand-line">${esc(brandOf(x) || x.c)}</div>
  <h3 data-d="${x.id}">${esc(x.n)}</h3><p class="spec">${esc(x.sp)}</p>
  ${x.p >= 5e6 ? `<span class="tag">Hỗ trợ lắp ráp / giao hàng</span>` : ""}
  <div class="stock-line ${x.stock > 0 && x.stock <= 5 ? "low" : ""}">${stockTxt(x)}</div>
  <div class="rate">${rating(x)}</div>
  <div class="price">${money(x.p)}${hasDisc(x) ? `<span class="old">${money(x.o)}</span>` : ""}</div>
  ${promoOf(x) ? `<div class="gift">🎁 ${esc(promoOf(x).label)}</div>` : ""}
  <button class="btn" data-add="${x.id}"${x.stock > 0 ? "" : " disabled"}>${x.stock > 0 ? "Thêm vào giỏ" : "Hết hàng"}</button>
  ${admin ? `<div class="adm"><label>Giá bán (₫)</label><input type="number" min="0" step="10000" value="${x.p}" data-price="${x.id}"><label>Tồn kho</label><input type="number" min="0" value="${x.stock}" data-stock="${x.id}"><label>Chèn hình sản phẩm</label><input type="file" accept="image/*" data-img="${x.id}"><button class="btn alt" style="margin-top:8px;width:100%" data-del="${x.id}">Ẩn sản phẩm</button></div>` : ""}</article>`).join("") : `<div class="panel" style="grid-column:1/-1"><b>Không tìm thấy sản phẩm phù hợp.</b><p class="spec">Thử bỏ bớt bộ lọc hoặc đổi từ khóa tìm kiếm.</p></div>`;
  if (fz) $("grid").insertAdjacentHTML("afterbegin", `<p class="spec" style="grid-column:1/-1">Không có kết quả chính xác cho "${esc(q)}". Đang hiển thị kết quả gần đúng.</p>`);
  document.querySelectorAll("[data-nav-cat]").forEach(b => b.classList.toggle("active", b.dataset.navCat === cat));
}

async function goShop() {
  drawCats(); drawGrid(); show("vShop"); loadSale(); const seq = navSeq;
  try { await loadProducts(); if (seq === navSeq) drawGrid() } catch (e) { if (!e.handled) showErr("netErr", e.message) }
}
$("sort").onchange = drawGrid;
$("q").oninput = () => { drawGrid(); drawSuggest() };

/* ===== Gợi ý khi gõ vào ô tìm kiếm (theo tên sản phẩm) ===== */
const sg = document.createElement("div"); sg.className = "suggest"; sg.hidden = true; $("q").parentElement.appendChild(sg);
function drawSuggest() {
  const raw = $("q").value.trim(), Q = sq(raw);
  if (!Q || !prods.length) { sg.hidden = true; return }
  const words = x => fold(x.n).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  let l = prods.filter(x => sq(x.n).includes(Q));
  if (!l.length) l = prods.filter(x => smatch(x, raw));
  if (!l.length) l = prods.filter(x => fuzzy(x, raw));
  const score = x => sq(x.n).startsWith(Q) ? 0 : words(x).some(w => w.startsWith(Q)) ? 1 : 2;
  l = l.map((x, i) => [x, score(x), i]).sort((a, b) => a[1] - b[1] || a[2] - b[2]).slice(0, 8).map(r => r[0]);
  if (!l.length) { sg.innerHTML = `<div class="sg-empty">Không có sản phẩm phù hợp</div>`; sg.hidden = false; return }
  sg.innerHTML = l.map(x => `<button type="button" class="sg-item" data-sg="${x.id}"><span class="sg-pic">${picHtml(x)}</span><span class="sg-name">${esc(x.n)}<small>${esc(brandOf(x) || x.c)}</small></span><b>${money(x.p)}</b></button>`).join("");
  sg.hidden = false
}
sg.onmousedown = e => e.preventDefault();
sg.onclick = e => { const b = e.target.closest("[data-sg]"); if (!b) return; sg.hidden = true; $("q").value = ""; openDetail(+b.dataset.sg) };
$("q").onfocus = drawSuggest;
$("q").onkeydown = e => { if (e.key === "Escape" || e.key === "Enter") sg.hidden = true };
document.addEventListener("click", e => { if (!e.target.closest(".search-wrap")) sg.hidden = true });
$("cats").onclick = e => { const b = e.target.closest("[data-c]"); if (b) { cat = b.dataset.c; fl = newF(); drawCats(); drawGrid() } };
function chooseCategory(c) { cat = c; fl = newF(); $("q").value = ""; show("vShop"); drawCats(); drawGrid(); document.querySelectorAll("[data-nav-cat]").forEach(b => b.classList.toggle("active", b.dataset.navCat === cat)); }
document.querySelectorAll("[data-nav-cat]").forEach(b => b.onclick = () => chooseCategory(b.dataset.navCat));
document.querySelectorAll("[data-tile-cat]").forEach(b => b.onclick = () => chooseCategory(b.dataset.tileCat));
document.querySelectorAll("[data-hero-cat]").forEach(b => b.onclick = () => chooseCategory(b.dataset.heroCat));
$("brandHome").onclick = e => { e.preventDefault(); chooseCategory("Tất cả") };
$("adminToggle").onclick = () => { if (!isAdmin()) return; admin = !admin; $("adminToggle").textContent = "Chế độ quản trị: " + (admin ? "Bật" : "Tắt"); if ($("vShop").hidden) goShop(); else drawGrid() };
async function addCart(id, variant, now = false) { cart = await api("POST", "/api/cart/add", { productId: id, variant, buyNow: now }); updCount() }
function flash(btn) { btn.textContent = "Đã thêm ✓"; setTimeout(() => { if (btn.isConnected) btn.textContent = "Thêm vào giỏ" }, 900) }
$("grid").onclick = e => {
  const b = e.target.closest("[data-add],[data-w],[data-del],[data-d]"); if (!b) return; const d = b.dataset;
  if (d.add) once("add" + d.add, async () => { if (!session) { show("vLogin"); showErr("loginErr", "Vui lòng đăng nhập để thêm sản phẩm vào giỏ hàng."); return } await addCart(+d.add, 0); flash(b) });
  else if (d.w) once("wish" + d.w, async () => { if (!session) { show("vLogin"); showErr("loginErr", "Vui lòng đăng nhập để lưu sản phẩm yêu thích."); return } const p = prods.find(x => x.id === +d.w); await api("POST", "/api/wishlist", { productId: p.id, on: !p.wish }); p.wish = !p.wish; drawGrid() });
  else if (d.del) { if (confirm("Xóa sản phẩm này?")) once("del" + d.del, async () => { await api("DELETE", "/api/admin/products/" + d.del); await loadProducts(); await loadCart(); drawGrid() }) }
  else openDetail(+d.d)
};
function readImg(f) { return new Promise((ok, fail) => { const bad = () => fail(new Error("Không đọc được file ảnh này. Hãy chọn ảnh JPG, PNG hoặc WEBP.")); const r = new FileReader(); r.onerror = bad; r.onload = () => { const im = new Image(); im.onerror = bad; im.onload = () => { const k = Math.min(1, 900 / Math.max(im.width, im.height)), c = document.createElement("canvas"); c.width = Math.max(1, Math.round(im.width * k)); c.height = Math.max(1, Math.round(im.height * k)); const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(im, 0, 0, c.width, c.height); ok(c.toDataURL("image/jpeg", .82)) }; im.src = r.result }; r.readAsDataURL(f) }) }
$("grid").onchange = e => {
  const t = e.target, id = t.dataset.price || t.dataset.stock || t.dataset.img; if (!id || !isAdmin()) return;
  once("edit" + id + (t.dataset.price ? "p" : t.dataset.stock ? "s" : "i"), async () => {
    let body;
    if (t.dataset.price) { const v = Math.round(+t.value); if (!(v > 0)) throw new Error("Giá bán phải lớn hơn 0."); body = { price: v } }
    else if (t.dataset.stock) { if (t.value.trim() === "") throw new Error("Vui lòng nhập số tồn kho."); body = { stock: Math.max(0, Math.round(+t.value) || 0) } }
    else { if (!t.files[0]) return; body = { image: await readImg(t.files[0]) } }
    await api("PATCH", "/api/admin/products/" + id, body); await loadProducts(); drawGrid()
  },
    err => { report(err); drawGrid() })
};
$("aok").onclick = () => once("addProduct", async () => {
  const name = $("an").value.trim(), price = Math.round(+$("ap").value); if (!name || !(price > 0)) throw new Error("Hãy nhập tên và giá hợp lệ.");
  const body = { name, price, category: $("ac").value }; if ($("ai").files[0]) body.image = await readImg($("ai").files[0]);
  await api("POST", "/api/admin/products", body); $("an").value = $("ap").value = $("ai").value = ""; await loadProducts(); drawGrid()
});

/* ===== PC Builder: lựa chọn linh kiện, kiểm tra tương thích ở backend ===== */
const BUILD_SELECTS = { cpu: "buildCpu", motherboard: "buildBoard", ram: "buildRam", gpu: "buildGpu", storage: "buildStorage", psu: "buildPsu", case: "buildCase", cooler: "buildCooler" };
let lastBuildCheck = null;
function componentOptions(role, p) {
  const s = p.specs || {};
  if (role === "psu") return p.c === "Nguồn - Case - Tản" && Number(s.wattage) > 0;
  if (role === "case") return p.c === "Nguồn - Case - Tản" && !!s.supported_form_factors;
  if (role === "cooler") return p.c === "Nguồn - Case - Tản" && s.interface === "CPU Cooler";
  return p.c === ({ cpu: "CPU", motherboard: "Mainboard", ram: "RAM", gpu: "Card đồ họa", storage: "Ổ cứng" }[role]);
}
function selectedBuild() { const o = {}; for (const [role, id] of Object.entries(BUILD_SELECTS)) { const v = $(id).value; if (v) o[role] = Number(v) } return o }
function renderBuilderOptions() {
  for (const [role, id] of Object.entries(BUILD_SELECTS)) {
    const el = $(id), currentValue = el.value, opts = prods.filter(p => componentOptions(role, p)).sort((a, b) => a.p - b.p);
    const emptyText = ({ gpu: "Không chọn VGA rời", cooler: "Không chọn tản rời" })[role] || ({ cpu: "Chọn CPU", motherboard: "Chọn Mainboard", ram: "Chọn RAM", storage: "Chọn ổ cứng", psu: "Chọn nguồn", case: "Chọn vỏ case" })[role];
    el.innerHTML = `<option value="">${emptyText}</option>` + opts.map(p => `<option value="${p.id}">${esc(p.n)} · ${money(p.p)}${p.stock <= 0 ? " · Hết hàng" : ""}</option>`).join("");
    if (opts.some(p => String(p.id) === currentValue)) el.value = currentValue;
  }
}
function drawBuildSummary(check = null) {
  const choices = selectedBuild(), roles = Object.keys(BUILD_SELECTS), names = { cpu: "CPU", motherboard: "Mainboard", ram: "RAM", gpu: "Card đồ họa", storage: "SSD / HDD", psu: "Nguồn", case: "Vỏ case", cooler: "Tản nhiệt" };
  const picked = roles.filter(r => choices[r]).map(r => prods.find(p => p.id === choices[r])).filter(Boolean);
  $("buildSummary").innerHTML = picked.length ? picked.map(p => { const role = roles.find(r => choices[r] === p.id); return `<div class="build-line"><span>${names[role]}</span><b>${esc(p.n)}<br>${money(p.p)}</b></div>` }).join("") : `<p class="spec">Chọn linh kiện ở bên trái để xem cấu hình.</p>`;
  $("buildTotal").textContent = money(picked.reduce((a, p) => a + p.p, 0));
  if (check) {
    const el = $("buildStatus"); el.className = "build-status " + (check.compatible ? (check.warnings?.length ? "warn" : "good") : "bad");
    el.innerHTML = check.compatible ? `<b>✓ Cấu hình tương thích ở mức kiểm tra cơ bản.</b>${check.warnings?.length ? `<br>${check.warnings.map(esc).join("<br>")}` : ""}<br>Nguồn khuyến nghị tối thiểu: ${check.recommendedPsu || "—"}W` : `<b>Chưa thể xác nhận cấu hình.</b><br>${(check.errors || []).map(esc).join("<br>")}`;
  } else { $("buildStatus").className = "build-status"; $("buildStatus").textContent = "Hãy chọn linh kiện rồi bấm Kiểm tra tương thích." }
}
async function openBuilder() {
  if (!prods.length) await loadProducts(); renderBuilderOptions(); drawBuildSummary(); show("vBuilder");
}
async function checkBuildNow() {
  const components = selectedBuild();
  const result = await api("POST", "/api/pc-builder/check", { components }); lastBuildCheck = result; drawBuildSummary(result); return result;
}
Object.values(BUILD_SELECTS).forEach(id => $(id).onchange = () => { lastBuildCheck = null; drawBuildSummary() });
$("builderNav").onclick = () => once("builderOpen", openBuilder);
$("heroBuild").onclick = $("promoBuild").onclick = () => once("builderOpen", openBuilder);
$("backBuilder").onclick = goShop;
$("checkBuild").onclick = () => once("buildCheck", async () => { await checkBuildNow() });
$("clearBuild").onclick = () => { Object.values(BUILD_SELECTS).forEach(id => $(id).value = ""); lastBuildCheck = null; drawBuildSummary() };
$("buildAddCart").onclick = () => once("buildAddCart", async () => {
  if (!session) { show("vLogin"); showErr("loginErr", "Vui lòng đăng nhập để thêm cấu hình vào giỏ hàng."); return }
  const checked = lastBuildCheck || await checkBuildNow(); if (!checked.compatible) throw new Error("Cấu hình chưa tương thích. Vui lòng xem các cảnh báo.");
  cart = await api("POST", "/api/pc-builder/add-to-cart", { components: selectedBuild() }); updCount(); alert("Đã thêm các linh kiện trong cấu hình vào giỏ hàng."); show("vCart"); drawCart();
});
$("buildSave").onclick = () => once("buildSave", async () => {
  if (!session) { show("vLogin"); showErr("loginErr", "Vui lòng đăng nhập để lưu cấu hình PC."); return }
  const checked = lastBuildCheck || await checkBuildNow(); if (!checked.compatible) throw new Error("Cấu hình chưa tương thích nên chưa thể lưu.");
  const d = await api("POST", "/api/pc-builder/save", { components: selectedBuild(), name: $("buildName").value });
  alert(`Đã lưu cấu hình #${d.buildId}.`); await loadSavedBuilds();
});
async function loadSavedBuilds() {
  const d = await api("GET", "/api/pc-builder/builds");
  $("savedBuildList").innerHTML = d.builds.length ? d.builds.map(b => `<article class="saved-build-card"><b>${esc(b.name)}</b><small>${new Date(b.createdAt).toLocaleString("vi-VN")} · ${money(b.total)}</small><div class="spec">${b.items.map(i => esc(i.product_name)).join(" · ")}</div></article>`).join("") : `<p class="spec">Bạn chưa lưu cấu hình nào.</p>`;
}
$("loadBuilds").onclick = () => once("loadBuilds", async () => { if (!session) { show("vLogin"); showErr("loginErr", "Vui lòng đăng nhập để xem cấu hình đã lưu."); return } await loadSavedBuilds() });

/* ===== Đếm ngược ngày sale (giờ máy chủ) ===== */
let sale = null, saleOffset = 0, saleLoading = false;
async function loadSale() { if (saleLoading) return; saleLoading = true; try { sale = await api("GET", "/api/sale"); saleOffset = sale.now - Date.now(); tick() } catch (e) { } finally { saleLoading = false } }
function tick() {
  if (!sale) return; const f = x => String(x).padStart(2, "0"); let h;
  if (sale.label) {
    const s = Math.max(0, Math.floor((sale.slotEndsAt - Date.now() - saleOffset) / 1000));
    h = `⚡ <strong>${esc(sale.label)}</strong> — mã giảm giá khung giờ này kết thúc sau <b>${f(Math.floor(s / 3600))}:${f(Math.floor(s % 3600 / 60))}:${f(s % 60)}</b>`; if (!s) loadSale()
  }
  else h = `⚡ <strong>Ngày sale tiếp theo: ${esc(sale.next.date)}</strong> (${esc(sale.next.label)}) — còn <b>${sale.next.days} ngày</b>`;
  $("heroTxt").innerHTML = h
}
setInterval(() => { if (!$("vDetail").hidden) tick() }, 1000);
/* Khuyến mãi chỉ hiện khi đang trong khung giờ sale (sale.label có giá trị) */
const saleOn = () => !sale || !!sale.label;
const hasDisc = x => saleOn() && x.o > x.p;
const promoOf = x => saleOn() ? x.promo : null;
let lastOn = null;
async function syncSale() {
  await loadSale();
  const on = !!(sale && sale.label);
  if (lastOn === null || on !== lastOn) {
    if (lastOn !== null) { try { await loadProducts() } catch (e) { return } }
    if (!$("vShop").hidden) drawGrid();
    else if (!$("vDetail").hidden) drawDetail();
  }
  lastOn = on;
}
setInterval(syncSale, 15000);
syncSale();
let slide = 0; setInterval(() => {
  const sl = document.querySelectorAll(".slide"); if (!sl.length || $("vShop").hidden || cat !== "Tất cả") return;
  sl[slide].classList.remove("on"); slide = (slide + 1) % sl.length; sl[slide].classList.add("on");
  document.querySelectorAll(".dots i").forEach((d, i) => d.classList.toggle("on", i === slide))
}, 4000);

/* ===== Thư viện ảnh nhỏ ở trang chi tiết ===== */
const galStyle = document.createElement("style");
galStyle.textContent = `
#dPic .gal-main{width:100%;aspect-ratio:16/11;overflow:hidden;border-radius:12px;background:#f4f7fb}
#dPic .gal-main img,#dPic .gal-t img{width:100%;height:100%;object-fit:cover;display:block}
#dPic .gal-thumbs{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
#dPic .gal-t{width:76px;aspect-ratio:16/11;padding:0;overflow:hidden;border:2px solid #e3e8f0;border-radius:10px;background:#f4f7fb;cursor:pointer}
#dPic .gal-t.on{border-color:#1769ff}`;
document.head.appendChild(galStyle);
const GAL_DIR = "/assets/products/";
let gIdx = 0;
function galleryOf(x) {
  const main = x.img || productFallbackImage(x.c, x.n, x.specs);
  if (Array.isArray(x.imgs) && x.imgs.length) return x.imgs.map(src => ({ src }));
  if (!main) return [];
  if (x.c === "PC") return [{ src: main }, { src: main, f: true }, { src: main, o: "78% 50%" }, { src: main, o: "35% 40%" }, { src: main, o: "40% 72%" }];
  return [{ src: main }, { src: main, o: "50% 50%" }, { src: main, o: "15% 50%" }, { src: main, o: "85% 50%" }];
}
function galleryHtml(x) {
  const g = galleryOf(x); if (!g.length) return picHtml(x);
  if (gIdx >= g.length) gIdx = 0;
  const im = (it, alt) => `<img src="${esc(it.src)}" alt="${esc(alt)}" decoding="async"${it.f ? ` style="transform:scaleX(-1)"` : it.o ? ` style="transform:scale(1.9);transform-origin:${it.o}"` : ""}>`;
  return `<div class="gal-main">${im(g[gIdx], x.n)}</div>` + (g.length > 1 ? `<div class="gal-thumbs">${g.map((it, i) => `<button type="button" class="gal-t${i === gIdx ? " on" : ""}" data-g="${i}" aria-label="Xem ảnh ${i + 1}">${im(it, "Ảnh " + (i + 1))}</button>`).join("")}</div>` : "");
}
$("dPic").onclick = e => { const b = e.target.closest("[data-g]"); if (!b) return; gIdx = +b.dataset.g; $("dPic").innerHTML = galleryHtml(current()) };
/* ===== Chi tiết sản phẩm và đánh giá ===== */
const current = () => prods.find(x => x.id === curId);
function drawRelatedProducts(product) {
  const host = $("relatedProducts");
  if (!host || !product) return;

  // Ưu tiên sản phẩm cùng danh mục
  let related = prods.filter(x =>
    Number(x.id) !== Number(product.id) &&
    x.c === product.c &&
    x.stock > 0
  );

  // Nếu không đủ sản phẩm cùng danh mục thì bổ sung cùng thương hiệu
  if (related.length < 4) {
    const more = prods.filter(x =>
      Number(x.id) !== Number(product.id) &&
      x.brand === product.brand &&
      x.stock > 0 &&
      !related.some(r => r.id === x.id)
    );

    related = [...related, ...more];
  }

  // Nếu vẫn chưa đủ thì lấy thêm sản phẩm còn hàng
  if (related.length < 4) {
    const more = prods.filter(x =>
      Number(x.id) !== Number(product.id) &&
      x.stock > 0 &&
      !related.some(r => r.id === x.id)
    );

    related = [...related, ...more];
  }

  related = related.slice(0, 4);

  if (!related.length) {
    host.innerHTML = `<p class="spec">Chưa có sản phẩm liên quan.</p>`;
    return;
  }

  host.innerHTML = related.map(x => `
    <article class="card">
      <div class="pic" data-related="${x.id}">
        ${picHtml(x)}
      </div>

      <div class="brand-line">${esc(x.brand || x.c)}</div>

      <h3 data-related="${x.id}">
        ${esc(x.n)}
      </h3>

      <div class="rate">${rating(x)}</div>

      <div class="price">
        ${money(x.p)}
        ${x.o > x.p ? `<span class="old">${money(x.o)}</span>` : ""}
      </div>

      <div class="stock-line">
        ${stockTxt(x)}
      </div>

      <button class="btn alt"
        type="button"
        data-related="${x.id}">
        Xem chi tiết
      </button>
    </article>
  `).join("");
}

// Bấm vào sản phẩm liên quan để mở trang chi tiết
$("relatedProducts").onclick = e => {
  const item = e.target.closest("[data-related]");
  if (!item) return;

  openDetail(Number(item.dataset.related));
};
function productSpecHtml(x) {
  const s = x.specs || {}, a = s.attributes || {};
  const rows = [["Thương hiệu", brandOf(x) || "Đang cập nhật"], ["Socket", s.socket], ["Chuẩn RAM", s.memory_type], ["Kích thước", s.form_factor], ["Dung lượng", s.capacity_gb ? `${s.capacity_gb}${x.c === "Màn hình" ? " inch" : " GB"}` : ""], ["Bộ nhớ VGA", s.gpu_memory_gb ? `${s.gpu_memory_gb} GB` : ""], ["Công suất nguồn", s.wattage ? `${s.wattage} W` : ""], ["Giao tiếp", s.interface], ["Nhu cầu", ({ gaming: "Gaming", office: "Văn phòng", creator: "Đồ họa / Workstation", storage: "Lưu trữ" })[s.use_case] || ""], ["Bảo hành", s.warranty_months ? `${s.warranty_months} tháng` : ""]].filter(r => r[1]);
  for (const [k, v] of Object.entries(a)) { if (v !== null && v !== undefined && v !== "") rows.push([k.replaceAll("_", " "), String(v)]) }
  if (!rows.length) return "";
  return `<div class="product-spec-table"><h3>Thông số kỹ thuật</h3>${rows.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}</div>`;
}
function drawDetail() {
  const x = current(); if (!x) { goShop(); return false } const v = x.v || [["", 0]]; if (curV >= v.length) curV = 0;
  $("dPic").innerHTML = galleryHtml(x);
  $("dInfo").innerHTML = `<h2 style="margin:0">${esc(x.n)}</h2><div class="rate">${rating(x)}</div>
  <div class="price" style="font-size:1.6rem">${money(x.p + v[curV][1])}${hasDisc(x) ? `<span class="old">${money(x.o + v[curV][1])}</span>` : ""}</div>
  ${x.v ? `<p class="spec">Chọn phiên bản</p><div class="tools">${v.map((o, i) => `<button class="chip" aria-pressed="${i === curV}" data-v="${i}">${esc(o[0])}</button>`).join("")}</div>` : ""}
  <p>${esc(x.d)}</p><p class="spec">${esc(x.sp)}</p>
  ${productSpecHtml(x)}
  ${promoOf(x) ? `<div class="gift" style="margin:6px 0 10px;font-size:.95rem">🎁 KHUYẾN MÃI: ${esc(promoOf(x).label)} (trị giá ${money(promoOf(x).giftValue)})</div>` : ""}
  <p class="spec">✔ Hỗ trợ tư vấn · ✔ Bảo hành theo hãng / nhà phân phối · ✔ Kiểm tra hàng trước khi giao</p>
  <p class="spec">${stockTxt(x)}</p>
  <div class="tools"><button class="btn alt" id="dAdd"${x.stock > 0 ? "" : " disabled"}>Thêm vào giỏ</button><button class="btn" id="dBuy"${x.stock > 0 ? "" : " disabled"}>Mua ngay</button></div>`;
  return true
}
async function openDetail(id) {
  curId = id;
curV = 0;
gIdx = 0;

$("dRev").innerHTML = "";

if (!drawDetail()) return;

show("vDetail");
drawRelatedProducts(current());
loadSale();
  try {
    const R = (await api("GET", `/api/products/${id}/reviews`)).reviews; if (curId !== id) return;
    $("dRev").innerHTML = `<h3 style="margin-top:0">Đánh giá sản phẩm</h3>` + (R.length ? R.map(r => `<div class="row" style="grid-template-columns:1fr"><div><strong>${esc(r.user)}</strong> <span class="rate">${stars(r.rating)}</span> <span class="tag">✔ Đã mua hàng</span><br>${esc(r.text)}</div></div>`).join("") : `<p class="spec">Chưa có đánh giá.</p>`)
  }
  catch (e) { report(e) }
}
$("dInfo").onclick = e => {
  const t = e.target.closest("button"); if (!t) return;
  if (t.dataset.v != null) { curV = +t.dataset.v; drawDetail() }
  else if (t.id === "dAdd") once("dAdd", async () => { await addCart(curId, curV); flash(t) });
  else if (t.id === "dBuy") openBuyNow()
};
/* ===== Cửa sổ "Mua ngay": chọn loại + số lượng rồi mới sang thanh toán ===== */
const bnStyle = document.createElement("style");
bnStyle.textContent = `
.bn{position:fixed;inset:0;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;z-index:1000;padding:16px}
.bn[hidden]{display:none}
.bn-box{position:relative;background:#fff;border-radius:16px;padding:20px;width:100%;max-width:440px;max-height:90vh;overflow:auto;box-shadow:0 20px 50px rgba(0,0,0,.3)}
.bn-x{position:absolute;top:10px;right:12px;border:0;background:transparent;font-size:1.2rem;cursor:pointer}
.bn-head{display:flex;gap:14px;align-items:center;margin-bottom:14px;padding-right:24px}
.bn-pic{width:90px;height:90px;flex:none;border-radius:10px;overflow:hidden;border:1px solid #e3e8f0;background:#f4f7fb}
.bn-pic img,.bn-pic .dev{width:100%;height:100%;object-fit:cover}
.bn-row{display:flex;justify-content:space-between;align-items:center;margin:14px 0}`;
document.head.appendChild(bnStyle);
const bn = document.createElement("div"); bn.className = "bn"; bn.hidden = true; document.body.appendChild(bn);
let bnQty = 1;
function closeBuyNow() { bn.hidden = true; document.body.style.overflow = "" }
function openBuyNow() {
  if (!session) { show("vLogin"); showErr("loginErr", "Vui lòng đăng nhập để mua hàng."); return }
  const x = current(); if (!x || x.stock <= 0) return;
  bnQty = 1; drawBuyNow(); bn.hidden = false; document.body.style.overflow = "hidden"
}
function drawBuyNow() {
  const x = current(); if (!x) { closeBuyNow(); return }
  const v = x.v || [["", 0]]; if (curV >= v.length) curV = 0;
  bnQty = Math.min(Math.max(1, bnQty), Math.max(1, x.stock));
  const unit = x.p + v[curV][1];
  bn.innerHTML = `<div class="bn-box" role="dialog" aria-modal="true" aria-label="Mua ngay">
  <button class="bn-x" data-bnx="1" aria-label="Đóng">✕</button>
  <div class="bn-head"><div class="bn-pic">${picHtml(x)}</div><div><strong>${esc(x.n)}</strong><div class="price">${money(unit)}</div><div class="spec">${stockTxt(x)}</div></div></div>
  ${x.v ? `<p class="spec">Chọn loại</p><div class="tools">${v.map((o, i) => `<button class="chip" aria-pressed="${i === curV}" data-bnv="${i}">${esc(o[0])}</button>`).join("")}</div>` : ""}
  <div class="bn-row"><span>Số lượng</span><div class="qty"><button data-bnq="-1" aria-label="Giảm">−</button>${bnQty}<button data-bnq="1" aria-label="Tăng">+</button></div></div>
  <div class="bn-row"><span>Tạm tính</span><b>${money(unit * bnQty)}</b></div>
  <button class="btn" data-bnbuy="1" style="width:100%">Mua</button></div>`
}
bn.onclick = e => {
  if (e.target === bn) return closeBuyNow();
  const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
  if (d.bnx) closeBuyNow();
  else if (d.bnv != null) { curV = +d.bnv; drawBuyNow(); drawDetail() }
  else if (d.bnq) { const x = current(); bnQty = Math.min(Math.max(1, x.stock), Math.max(1, bnQty + +d.bnq)); drawBuyNow() }
  else if (d.bnbuy) once("dBuy", async () => {
    cart = await api("POST", "/api/cart/add", { productId: curId, variant: curV, buyNow: true, qty: bnQty });
    let line = cart.lines.find(l => l.selected), guard = 0;
    while (line && line.qty !== bnQty && guard++ < 100) {
      const key = line.key;
      cart = await api("POST", "/api/cart/qty", { key, delta: bnQty > line.qty ? 1 : -1 });
      line = cart.lines.find(l => l.key === key);
    }
    updCount(); closeBuyNow(); setBuyNow(true); await startPay()
  })
};
document.addEventListener("keydown", e => { if (e.key === "Escape" && !bn.hidden) closeBuyNow() });
$("bDet").onclick = $("back1").onclick = $("bCart").onclick = $("home").onclick = goShop;

/* ===== Giỏ hàng ===== */
const giftShort = c => c.giftShort.map(g => `<p class="spec" style="color:var(--bad)">🎁 Quà tặng ${esc(g.short)} chỉ còn ${g.got}/${g.want} (kho đã hết).</p>`).join("");
function drawCart() {
  const L = cart.lines, sel = L.filter(l => l.selected); $("selErr").hidden = true;
  $("items").innerHTML = L.length ? `<label class="row" style="grid-template-columns:auto 1fr;align-items:center;font-weight:700;cursor:pointer"><input type="checkbox" id="selAll" ${sel.length === L.length ? "checked" : ""}> Chọn tất cả (${L.length} sản phẩm)</label>` +
    L.map(l => `<div class="row" style="grid-template-columns:auto 1fr auto;align-items:center"><input type="checkbox" data-sel="${l.key}" ${l.selected ? "checked" : ""} aria-label="Chọn ${esc(l.name)}"><div><strong>${esc(l.name)}</strong>${l.variantName ? ` <span class="spec">(${esc(l.variantName)})</span>` : ""}<br><span class="spec">${money(l.price)}${l.qty > l.stock ? ` · <b style="color:var(--bad)">kho chỉ còn ${l.stock}</b>` : ""}</span></div>
  <div class="qty"><button data-d="-1" data-id="${l.key}" aria-label="Giảm">−</button>${l.qty}<button data-d="1" data-id="${l.key}" aria-label="Tăng">+</button></div></div>`).join("") +
    cart.gifts.map(g => `<div class="row" style="grid-template-columns:auto 1fr auto;align-items:center"><span>🎁</span><div><strong>${esc(g.name)}</strong><br><span class="spec">Miễn phí · Quà tặng kèm khuyến mãi</span></div><div class="qty">× ${g.qty}</div></div>`).join("") + giftShort(cart) +
    (sel.length ? `<p class="spec">${cart.shipping ? "Mua thêm " + money(cart.freeShipFrom - cart.subtotal) + " để được miễn phí vận chuyển." : "Các sản phẩm đã chọn được miễn phí vận chuyển."}</p>` : `<p class="spec">Chưa chọn sản phẩm nào để mua.</p>`) : `<p class="spec">Giỏ hàng đang trống. Hãy chọn sản phẩm ở trang chủ.</p>`;
  $("cartSum").textContent = money(cart.subtotal); $("selCnt").textContent = cart.selectedCount; updCount()
}
async function openCart() { setBuyNow(false); drawCart(); show("vCart"); const seq = navSeq; try { await loadCart(); if (seq === navSeq) drawCart() } catch (e) { report(e) } }
$("cartBtn").onclick = openCart;
$("items").onclick = e => { const b = e.target.closest("button[data-id]"); if (b) once("cart", async () => { cart = await api("POST", "/api/cart/qty", { key: b.dataset.id, delta: +b.dataset.d }); drawCart() }) };
$("items").onchange = e => {
  const t = e.target; let body;
  if (t.id === "selAll") body = { all: true, selected: t.checked }; else if (t.dataset.sel) body = { key: t.dataset.sel, selected: t.checked }; else return;
  once("cart", async () => { cart = await api("POST", "/api/cart/select", body); drawCart() }, err => { report(err); drawCart() })
};

/* ===== Thanh toán ===== */
function setBuyNow(on) { buyNow = on; $("bPay").textContent = on ? "← Quay lại sản phẩm" : "← Quay lại giỏ hàng"; $("back2").textContent = on ? "Quay lại sản phẩm" : "Quay lại giỏ hàng" }
$("bPay").onclick = $("back2").onclick = () => { if (buyNow && current()) { setBuyNow(false); drawDetail(); show("vDetail") } else openCart() };
const payMethod = () => document.querySelector('input[name=pm]:checked').value;
function codeNote(text, ok) { $("codeMsg").className = ok ? "okmsg" : "err"; $("codeMsg").textContent = text }
function drawPay() {
  const c = quote.cart, sel = c.lines.filter(l => l.selected);
  $("payItems").innerHTML = sel.map(l => `<div class="line"><span>${esc(l.name)}${l.variantName ? " (" + esc(l.variantName) + ")" : ""} × ${l.qty}</span><span>${money(l.price * l.qty)}</span></div>`).join("") + c.gifts.map(g => `<div class="line"><span>🎁 ${esc(g.name)} × ${g.qty}</span><span>Miễn phí</span></div>`).join("") + giftShort(c);
  $("pSub").textContent = money(c.subtotal); $("pDis").textContent = quote.discount ? "− " + money(quote.discount) : "0 ₫"; $("pShip").textContent = c.shipping ? money(c.shipping) : "Miễn phí"; $("pTot").textContent = money(quote.total); updBank()
}
function updBank() { const on = payMethod() === "bank" && !!CFG.bank; $("bankBox").hidden = !on; if (on && quote) { $("bkAmt").textContent = money(quote.total); $("bkRef").textContent = payCode } }
document.querySelectorAll('input[name=pm]').forEach(r => r.onchange = updBank);
async function refreshQuote() {
  quote = await api("POST", "/api/checkout/quote", { coupon: applied }); cart = quote.cart; updCount();
  if (applied && quote.couponError) { codeNote("Mã " + applied + " không còn phù hợp với đơn hàng hiện tại nên đã được gỡ."); applied = ""; $("cc").value = "" }
  drawPay()
}
async function startPay() {
  let d; try { d = await api("POST", "/api/checkout/start", {}) } catch (e) { if (e.status === 400) { drawCart(); show("vCart"); $("selErr").hidden = false; return } throw e }
  if (d.code !== payCode) { payCode = d.code; $("bkOk").checked = false }
  if (!payTouched.cn) $("cn").value = session.fullName || session.name; if (!payTouched.cp) $("cp").value = session.phone || ""; if (!payTouched.ca) $("ca").value = session.address || "";
  $("payErr").hidden = true; await refreshQuote(); show("vPay")
}
["cn", "cp", "ca"].forEach(i => $(i).addEventListener("input", () => payTouched[i] = true));
$("toPay").onclick = () => { if (!cart.selectedCount) { $("selErr").hidden = false; return } once("toPay", startPay) };
$("applyCode").onclick = () => once("code", async () => {
  const k = $("cc").value.trim().toUpperCase();
  if (!k) { applied = ""; $("codeMsg").className = ""; $("codeMsg").textContent = ""; return refreshQuote() }
  const q = await api("POST", "/api/checkout/quote", { coupon: k }); quote = q; cart = q.cart;
  if (q.couponError) { applied = ""; codeNote(q.couponError) } else { applied = q.coupon; codeNote("Đã áp dụng mã " + q.coupon + ". " + q.couponDesc, true) } drawPay()
});
async function openCodes() {
  if (!$("codeList").hidden) return; try {
    const d = await api("GET", "/api/coupons");
    if (document.activeElement !== $("cc")) return;
    $("codeList").innerHTML = `<div class="spec" style="padding:8px 12px;font-weight:700">${esc(d.title)}</div>` + d.codes.map(c => `<button type="button" data-code="${esc(c.code)}"${c.eligible ? "" : ' class="off"'}><b>${esc(c.code)}</b><span>${esc(c.desc)}</span>${d.sale ? `<span>🟢 Đang diễn ra${c.eligible ? "" : " · đơn chưa đủ điều kiện"}</span>` : c.eligible ? "" : "<span>Đơn chưa đủ điều kiện</span>"}</button>`).join("");
    $("codeList").hidden = false
  } catch (e) { report(e) }
}
$("cc").onclick = $("cc").onfocus = openCodes;
$("codeList").onclick = e => { const b = e.target.closest("[data-code]"); if (b) { $("cc").value = b.dataset.code; $("codeList").hidden = true; $("applyCode").click() } };
document.addEventListener("click", e => { if (!e.target.closest("#cc,#codeList")) $("codeList").hidden = true });
$("buy").onclick = () => once("buy", async () => {
  $("buy").disabled = true;
  try {
    const d = await api("POST", "/api/orders", { code: payCode, name: $("cn").value, phone: $("cp").value, address: $("ca").value, coupon: applied, payMethod: payMethod(), bankConfirmed: $("bkOk").checked, expectedTotal: quote.total });
    const o = d.order; payTouched = {}; lastId = o.id; applied = ""; payCode = ""; $("cc").value = ""; $("codeMsg").textContent = ""; $("bkOk").checked = false;
    if (d.payUrl) { location.href = d.payUrl; return }
    $("doneTxt").textContent = `Cảm ơn ${o.n}! Mã đơn ${o.id}, tổng thanh toán ${money(o.total)}. Chúng tôi sẽ gọi ${o.p} để xác nhận và giao đến: ${o.a}. Dự kiến giao hàng: ${dmy(o.eta[0])} – ${dmy(o.eta[1])}.${o.pm === "bank" ? " Vui lòng chuyển khoản trong 24 giờ, quá hạn đơn sẽ tự hủy; đơn được xác nhận sau khi shop nhận được tiền." : ""}`;
    show("vDone"); await loadCart(); refreshNotif()
  }
  finally { $("buy").disabled = false }
},
  async e => {
    showErr("payErr", e.message); const d = e.data || {};
    try {
      if (d.restart) { payCode = ""; await openCart(); alert(e.message); return }
      if (d.couponRemoved) { applied = ""; $("cc").value = ""; codeNote(d.reason) }
      if (e.status === 409) await refreshQuote()
    } catch (x) { report(x) }
  });

/* ===== Hiển thị đơn hàng ===== */
function etaHtml(x) {
  if (x.cx) return "";
  if (x.st >= 4) return `<p class="spec">✔ Đã giao thành công lúc ${when(x.log[4])}</p>`;
  return `<p class="eta">🚚 Dự kiến giao hàng: <strong>${dmy(x.eta[0])} – ${dmy(x.eta[1])}</strong> (trước 20:00)</p>`
}
function refundText(x, where) { return x.refund === "done" ? "Đơn đã hủy, tiền đã được hoàn lại" : x.paid ? `Đơn đã hủy, tiền ${where} trong 3-7 ngày làm việc` : "Đơn đã hủy, không phát sinh thanh toán" }
function payHtml(x) {
  if (x.pm === "bank") return `<p class="spec">Thanh toán: Chuyển khoản ngân hàng · <strong>${x.cx ? refundText(x, "đã chuyển sẽ được hoàn lại") : x.paid ? "Đã nhận tiền" : "Chờ chuyển khoản"}</strong></p>` +
    (x.waitPay && !x.cx ? `<p class="eta">⏳ Chuyển khoản trước ${when(x.payDeadline)}${x.mine && CFG.bank ? ` vào ${esc(CFG.bank.name)}, số tài khoản <b>${esc(CFG.bank.account)}</b> (${esc(CFG.bank.holder)}), số tiền <b>${money(x.total)}</b>, nội dung <b>${esc(x.id)}</b>` : ""}. Quá hạn đơn sẽ tự hủy. Chưa nhận tiền thì shop chưa chuẩn bị hàng.</p>` : "");
  if (x.pm === "card") return `<p class="spec">Thanh toán: Thẻ qua VNPAY · <strong>${x.cx ? refundText(x, "sẽ hoàn về thẻ") : x.paid ? "Đã thanh toán" : "Chờ thanh toán"}</strong></p>` +
    (x.waitPay && !x.cx ? `<p class="eta">⏳ Thanh toán trước ${when(x.payDeadline)}, quá hạn đơn sẽ tự hủy.</p>` : "");
  return `<p class="spec">Thanh toán: Khi nhận hàng (COD) · <strong>${x.cx ? "Không thu tiền" : x.st >= 4 ? "Đã thu tiền mặt khi giao" : "Thu " + money(x.total) + " khi nhận hàng"}</strong></p>`
}
function retBadge(x) {
  const r = x.ret; if (!r) return "";
  return `<p class="eta">↩ Đổi trả: ${r.rej ? "Bị từ chối" : r.st === 3 ? "Đã hoàn tiền " + money(x.total) : RSTEPS[r.st] + (r.st === 1 && !r.ship ? " (cần chọn đơn vị vận chuyển lấy hàng)" : "") + " · hoàn tiền dự kiến trước " + day(r.due)}</p>`
}
const stepsHtml = (names, st, log) => `<ol class="steps">${names.map((t, i) => `<li class="${i <= st ? "on" : ""}${i === st ? " cur" : ""}">${t}${log[i] ? `<small>${when(log[i])}</small>` : ""}</li>`).join("")}</ol>`;
function ownerPayButtons(x, attr) {
  if (!x.mine || x.cx || !x.waitPay) return "";
  if (x.pm === "card") return `<button class="btn" data-repay="${x.id}">Thanh toán ngay</button> `;
  return CFG.demo ? `<button class="btn" ${attr}="${x.id}">Giả lập: ngân hàng báo đã nhận tiền</button> ` : ""
}

/* ===== Danh sách đơn hàng / quản lý đơn hàng ===== */
function drawOrders() {
  const A = isAdmin();
  $("ordTitle").textContent = A ? "Quản lý đơn hàng" : "Đơn hàng của tôi";
  $("ordList").innerHTML = orderList.length ? orderList.map(x => {
    const r = x.ret, btn = [`<button class="btn alt" data-view="${x.id}">Xem chi tiết</button>`, ownerPayButtons(x, "data-sim")];
    if (A && x.pm === "bank" && !x.paid && !x.cx) btn.push(`<button class="btn alt" data-paid="${x.id}">Xác nhận đã nhận tiền</button>`);
    if (A && x.refund === "due") btn.push(`<span class="spec">💸 Cần hoàn ${money(x.total)} cho khách.</span><button class="btn" data-refunded="${x.id}">Xác nhận đã hoàn tiền đơn hủy</button>`);
    if (A && (x.payments || []).some(p => p.result === "duplicate" || p.result === "amount_mismatch")) btn.push(`<span class="spec" style="color:var(--bad)">⚠ Có giao dịch trùng hoặc sai số tiền, cần đối soát.</span>`);
    if (A && r && !r.rej && r.st < 3) {
      if (r.st === 1 && !r.ship) btn.push(`<span class="spec">⏳ Chờ khách gửi thông tin vận chuyển trả hàng.</span>`);
      else btn.push(`<button class="btn" data-radv="${x.id}" data-from="${r.st}">${["Duyệt yêu cầu trả hàng", "Xác nhận đã nhận lại hàng", "Xác nhận đã hoàn tiền"][r.st]}</button>` + (r.st === 0 ? ` <button class="btn alt" data-rrej="${x.id}">Từ chối</button>` : ""))
    }
    if (!A && x.canCancel) btn.push(`<button class="btn alt" data-cancel="${x.id}">Hủy đơn</button>`);
    if (A && x.st < 4 && !x.cx) btn.push(x.waitPay ? `<span class="spec">⏳ Chờ nhận tiền thanh toán nên chưa xử lý đơn.</span>` : `<button class="btn" data-adv="${x.id}" data-from="${x.st}">${x.st === 2 ? (pendHand === x.id ? "⚠ Bấm lần nữa để xác nhận bàn giao cho đơn vị vận chuyển (khách sẽ không sửa được nữa)" : "Cập nhật: " + STEPS[3] + " (bàn giao vận chuyển)") : "Cập nhật: " + STEPS[x.st + 1]}</button>`);
    return `<div class="panel" style="margin-bottom:14px">
  <div class="line"><strong>${x.id}${x.cx ? " (Đã hủy)" : ""}</strong><span>${money(x.total)}</span></div>
  <p class="spec">${esc(x.n)} · ${esc(x.p)} · ${esc(x.a)}${A ? " · tài khoản: " + esc(x.user) : ""}</p>
  <p class="spec">${x.items.map(i => esc(i.n) + " × " + i.q).join(", ")}${x.code ? " · mã " + esc(x.code) : ""}</p>
  ${etaHtml(x)}${payHtml(x)}${retBadge(x)}${stepsHtml(STEPS, x.st, x.log)}
  <div class="tools">${btn.join(" ")}</div></div>`
  }).join("") : `<p class="spec">Chưa có đơn hàng nào.</p>`;
  $("ordMore").hidden = !ordersMore
}
async function fetchOrders(offset = 0) {
  const d = await api("GET", `/api/orders?scope=${isAdmin() ? "all" : "mine"}&offset=${offset}`);
  orderList = offset ? [...orderList, ...d.orders.filter(o => !orderList.some(x => x.id === o.id))] : d.orders; ordersMore = d.more
}
async function openOrders() {
  pendHand = ""; $("ordList").innerHTML = `<p class="spec">Đang tải…</p>`; $("ordMore").hidden = true; show("vOrders"); const seq = navSeq;
  try { await fetchOrders(); if (seq === navSeq) drawOrders(); refreshNotif() } catch (e) { report(e) }
}
$("ordMore").onclick = () => once("more", async () => { await fetchOrders(orderList.length); drawOrders() });
function replaceOrder(o) { const i = orderList.findIndex(x => x.id === o.id); if (i >= 0) orderList[i] = o }
/* Gửi một thao tác trên đơn rồi vẽ lại; nếu lỗi thì tải lại trạng thái mới nhất. */
function orderAction(id, path, body, redraw) {
  return once("order" + id, async () => { const d = await api("POST", `/api/orders/${id}/${path}`, body || {}); await redraw(d.order) },
    async e => { report(e); if (e.status === 409) try { await redraw((await api("GET", "/api/orders/" + id)).order) } catch (x) { report(x) } })
}
const inList = o => { replaceOrder(o); drawOrders(); refreshNotif() };
function demoPay(id, after) { return once("order" + id, async () => { await api("POST", `/api/demo/orders/${id}/pay`, {}); await after((await api("GET", "/api/orders/" + id)).order) }) }
function payNow(id) { return once("order" + id, async () => { location.href = (await api("POST", `/api/orders/${id}/pay`, {})).payUrl }) }
$("ordList").onclick = e => {
  const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
  if (d.view) { fromAcct = false; viewOrder(d.view) }
  else if (d.sim) demoPay(d.sim, inList);
  else if (d.repay) payNow(d.repay);
  else if (d.paid) { if (confirm("Xác nhận shop ĐÃ NHẬN đủ tiền của đơn " + d.paid + "?")) orderAction(d.paid, "confirm-payment", {}, inList) }
  else if (d.refunded) { if (confirm("Xác nhận đã chuyển tiền hoàn cho khách?")) orderAction(d.refunded, "refunded", {}, inList) }
  else if (d.radv) { if (d.from !== "2" || confirm("Xác nhận đã chuyển tiền hoàn cho khách?")) orderAction(d.radv, "return/advance", { from: +d.from }, inList) }
  else if (d.rrej) { if (confirm("Từ chối yêu cầu trả hàng này?")) orderAction(d.rrej, "return/reject", {}, inList) }
  else if (d.cancel) { if (confirm("Bạn chắc chắn muốn hủy đơn này?")) orderAction(d.cancel, "cancel", {}, inList) }
  else if (d.adv) { if (d.from === "2" && pendHand !== d.adv) { pendHand = d.adv; drawOrders(); return } pendHand = ""; orderAction(d.adv, "advance", { from: +d.from }, inList) }
};

/* ===== Chi tiết đơn hàng ===== */
const POLICY = `<p class="spec">Sau khi nhận hàng bạn có <b>30 ngày</b> để đổi trả. Yêu cầu trong <b>3 ngày đầu</b>: xử lý nhanh, trả hàng và hoàn tiền trong 3 ngày. Từ ngày thứ 4 đến ngày 30: trả hàng và nhận hoàn tiền trong 7 ngày xử lý.</p>`;
function editBox(o) {
  const hist = o.edits.count ? `<p class="spec">Đã chỉnh sửa ${o.edits.count} lần, gần nhất lúc ${when(o.edits.last)}.</p>` : "";
  if (o.cx) return hist;
  if (!o.canEdit) return hist + `<p class="eta">🔒 Đơn đã bàn giao cho đơn vị vận chuyển nên không thể thay đổi thông tin nhận hàng.</p>`;
  if (editing !== o.id) return hist + `<p class="spec">Bạn có thể sửa thông tin nhận hàng đến hết bước "Đang chuẩn bị hàng", trước khi đơn được bàn giao cho đơn vị vận chuyển.</p><button class="btn alt" data-edit="${o.id}">✏️ Sửa thông tin nhận hàng</button>`;
  return hist + `<div class="err" id="editErr" role="alert" hidden></div><label for="en">Người nhận</label><input type="text" id="en" value="${esc(o.n)}"><label for="ep">Số điện thoại</label><input type="tel" id="ep" value="${esc(o.p)}"><label for="ea">Địa chỉ giao hàng</label><input type="text" id="ea" value="${esc(o.a)}"><div class="tools" style="margin-top:12px"><button class="btn" data-save="${o.id}">Lưu thay đổi</button><button class="btn alt" data-cancel-edit="1">Hủy</button></div>`
}
function retBox(o) {
  if (o.cx) return "";
  const H = '<div class="panel" style="margin-top:16px"><h3 style="margin-top:0">Đổi trả và hoàn tiền</h3>';
  if (o.st < 4) return "";
  if (o.ret) return H + retStatus(o) + '</div>';
  if (!o.mine) return H + '<p class="spec">Khách chưa gửi yêu cầu đổi trả.</p></div>';
  const w = o.returnWindow; if (!w) return "";
  const sim = CFG.demo ? `<p class="spec" style="margin-top:12px">Chế độ thử: giả lập đã nhận hàng cách đây ${[[0, "vừa nhận"], [5, "5 ngày"], [20, "20 ngày"], [40, "40 ngày"]].map(([n, l]) => `<button class="chip" data-simo="${o.id}" data-simd="${n}">${l}</button>`).join("")}</p>` : "";
  if (w.expired) return H + `<p class="err">Đã quá hạn đổi trả 30 ngày (hết hạn ${dmy(w.end)}).</p>` + sim + '</div>';
  const info = `<p class="eta">Nhận hàng lúc ${when(w.delivered)}. Còn <b>${w.daysLeft} ngày</b> đổi trả (đến ${dmy(w.end)}). Nếu yêu cầu ngay bây giờ: ${w.fast ? "<b>xử lý nhanh, hoàn trả hàng và hoàn tiền trong 3 ngày</b>" : "<b>xử lý trong 7 ngày</b>"}.</p>`;
  if (retForm !== o.id) return H + POLICY + info + `<button class="btn" data-rstart="${o.id}">Yêu cầu trả hàng / hoàn tiền</button>` + sim + '</div>';
  return H + info + `<div class="err" id="rErr" role="alert" hidden></div><label for="rr">Lý do</label><select id="rr" style="width:100%">${CFG.returnReasons.map(r => `<option>${esc(r)}</option>`).join("")}</select>
  <label for="rn">Mô tả chi tiết vấn đề (tối thiểu 10 ký tự)</label><input type="text" id="rn" maxlength="300">
  <label for="ri">Hình ảnh sản phẩm (tối đa 3 ảnh; bắt buộc nếu sản phẩm lỗi, sai mô tả hoặc thiếu hàng)</label><input type="file" id="ri" accept="image/*" multiple><div class="tools" id="rPrev" style="margin-top:8px"></div>
  ${o.pm !== "card" ? `<label for="ra">Tài khoản nhận hoàn tiền (ngân hàng, số tài khoản, tên chủ tài khoản)</label><input type="text" id="ra" maxlength="120">` : `<p class="spec">Tiền sẽ được hoàn về thẻ đã thanh toán.</p>`}
  <p class="spec">Bạn cần gửi trả toàn bộ sản phẩm kèm quà tặng (nếu có), còn nguyên tình trạng ban đầu.</p>
  <div class="tools"><button class="btn" data-rsubmit="${o.id}">Gửi yêu cầu</button><button class="btn alt" data-rcancel="1">Hủy</button></div></div>`
}
function retStatus(o) {
  const r = o.ret;
  return `<p class="spec">Lý do: <b>${esc(r.reason)}</b>${r.note ? " · " + esc(r.note) : ""}</p>${r.imgs.length ? `<div class="tools">${r.imgs.map(u => `<a href="${esc(u)}" target="_blank" rel="noopener"><img src="${esc(u)}" alt="Hình ảnh sản phẩm khách gửi" style="width:96px;height:96px;object-fit:cover;border-radius:8px;border:1px solid var(--line)"></a>`).join("")}</div>` : ""}${r.acct ? `<p class="spec">Hoàn tiền vào: ${esc(r.acct)}</p>` : ""}
  <p class="eta">${r.fast ? "⚡ Yêu cầu trong 3 ngày đầu: xử lý nhanh" : "Yêu cầu từ ngày thứ 4: xử lý trong 7 ngày"}. Hạn hoàn tiền dự kiến: <b>${day(r.due)}</b>.${r.late ? ' <b style="color:var(--bad)">Đã quá hạn xử lý.</b>' : ""}</p>
  ${r.rej ? `<p class="err">Yêu cầu đã bị từ chối lúc ${when(r.rejT)}.</p>` : stepsHtml(RSTEPS, r.st, r.log)}
  ${retShip(o)}${r.st === 3 ? `<p class="okmsg">Đã hoàn ${money(o.total)}.</p>` : ""}`
}
const isoDay = s => s.split("-").reverse().join("/");
function retShip(o) {
  const r = o.ret;
  if (r.rej || r.st < 1) return "";
  if (r.ship) {
    const x = r.ship, L = (a, b) => `<div class="line" style="gap:14px"><span>${a}</span><b style="text-align:right">${esc(b)}</b></div>`;
    return `<h4 style="margin:14px 0 6px">Thông tin vận chuyển trả hàng</h4>${L("Đơn vị vận chuyển", x.carrier)}${L("Mã vận đơn", x.code)}${L("Mã đơn hàng", x.orderId)}${L("Ngày hẹn lấy hàng", isoDay(x.date) + " · " + x.slot)}${L("Địa chỉ lấy hàng", x.from)}${L("Số điện thoại liên hệ", x.phone)}${L("Địa chỉ gửi đến", x.to)}` + (r.st < 2 && o.mine ? `<p class="eta">📦 Hãy đóng gói sản phẩm (kèm quà tặng nếu có), dán mã vận đơn và chờ đơn vị vận chuyển đến lấy đúng ngày hẹn.</p>` : "")
  }
  if (!o.mine) return `<p class="spec">⏳ Chờ khách gửi thông tin vận chuyển trả hàng.</p>`;
  const note = `<div class="eta">🔔 Yêu cầu trả hàng của bạn đã được chấp nhận. Vui lòng chọn đơn vị vận chuyển đến lấy hàng và gửi thông tin bên dưới trước ngày ${isoDay(r.pickupMax)}.</div>`;
  if (shipForm !== o.id) return note + `<button class="btn" data-shipstart="${o.id}">Chọn đơn vị vận chuyển và hẹn ngày lấy hàng</button>`;
  const opts = a => a.map(c => `<option>${esc(c)}</option>`).join("");
  return note + `<div class="err" id="sErr" role="alert" hidden></div>
  <label for="sc">Đơn vị vận chuyển đến lấy hàng</label><select id="sc" style="width:100%">${opts(CFG.carriers)}</select>
  <label for="sd">Ngày hẹn lấy hàng (đến hết ${isoDay(r.pickupMax)})</label><input type="date" id="sd" value="${r.pickupMin}" min="${r.pickupMin}" max="${r.pickupMax}" style="width:100%;padding:11px 12px;border:1px solid var(--line);border-radius:10px;background:var(--bg)">
  <label for="ss">Khung giờ</label><select id="ss" style="width:100%">${opts(CFG.pickupSlots)}</select>
  <label for="sf">Địa chỉ lấy hàng</label><input type="text" id="sf" value="${esc(o.a)}">
  <label for="sp">Số điện thoại liên hệ</label><input type="tel" id="sp" value="${esc(o.p)}">
  <div class="line" style="gap:14px;margin-top:10px"><span>Địa chỉ gửi đến</span><b style="text-align:right">${esc(CFG.returnAddress)}</b></div>
  <div class="line"><span>Mã đơn hàng</span><b>${esc(o.id)}</b></div>
  <label for="sw">Mã vận đơn trả hàng (do đơn vị vận chuyển cấp)</label><input type="text" id="sw" placeholder="Ví dụ: SPXVN012345678" maxlength="20">
  <div class="tools" style="margin-top:12px"><button class="btn" data-shipsubmit="${o.id}">Gửi thông tin</button><button class="btn alt" data-shipcancel="1">Hủy</button></div>`
}
function drawOrder() {
  const o = openOrder, A = isAdmin();
  $("odtBody").innerHTML = `<div class="panel" style="margin-bottom:16px"><div class="line"><h2 style="margin:0">Đơn ${esc(o.id)}</h2><span class="tag">${o.cx ? "Đã hủy" : STEPS[o.st]}</span></div>
  <p class="spec">Đặt lúc ${when(o.createdAt)}</p>${etaHtml(o)}</div>
  <div class="two"><div class="panel"><h3 style="margin-top:0">Thông tin nhận hàng</h3>
    <div class="line"><span>Người nhận</span><b>${esc(o.n)}</b></div>
    <div class="line"><span>Số điện thoại</span><b>${esc(o.p)}</b></div>
    <div class="line" style="gap:14px"><span>Địa chỉ</span><b style="text-align:right">${esc(o.a)}</b></div>
    ${A ? `<div class="line"><span>Tài khoản đặt</span><b>${esc(o.user)}</b></div>` : ""}
    ${editBox(o)}
    <h3>Thanh toán</h3>${payHtml(o)}<div class="tools">${ownerPayButtons(o, "data-sim")}</div></div>
  <div class="panel"><h3 style="margin-top:0">Sản phẩm</h3>
    ${o.items.map(i => `<div class="line" style="gap:14px"><span>${esc(i.n)} × ${i.q}</span><b>${i.price ? money(i.price * i.q) : "Miễn phí"}</b></div>`).join("")}
    <div class="line"><span>Tổng tiền hàng/span><span>${money(o.subtotal)}</span></div>
    <div class="line"><span>Giảm giá${o.code ? " (" + esc(o.code) + ")" : ""}</span><span>${o.discount ? "− " + money(o.discount) : "0 ₫"}</span></div>
    <div class="line"><span>Phí vận chuyển</span><span>${o.ship ? money(o.ship) : "Miễn phí"}</span></div>
    <div class="line t"><span>Tổng thanh toán</span><span>${money(o.total)}</span></div></div></div>
  <div class="panel" style="margin-top:16px"><h3 style="margin-top:0">Tiến trình đơn hàng</h3>${o.cx ? `<p class="err">Đơn hàng đã bị hủy.</p>` : stepsHtml(STEPS, o.st, o.log)}</div>${retBox(o)}`;
  if (retForm === o.id) prevImgs()
}
const inDetail = o => { openOrder = o; replaceOrder(o); drawOrder(); refreshNotif() };
async function viewOrder(id) {
  editing = retForm = shipForm = ""; retImgs = []; $("bOdt").textContent = fromAcct ? "← Quay lại tài khoản của tôi" : "← Quay lại danh sách đơn hàng";
  $("odtBody").innerHTML = `<p class="spec">Đang tải…</p>`; openOrder = null; show("vOdt"); const seq = navSeq;
  try { const d = await api("GET", "/api/orders/" + encodeURIComponent(id)); if (seq === navSeq) inDetail(d.order) } catch (e) { report(e) }
}
$("bOdt").onclick = () => { if (fromAcct) openAcct(); else openOrders() };
function prevImgs() { const el = $("rPrev"); if (el) el.innerHTML = retImgs.map((u, i) => `<span style="position:relative"><img src="${u}" alt="Ảnh ${i + 1}" style="width:80px;height:80px;object-fit:cover;border-radius:8px;border:1px solid var(--line)"><button type="button" class="chip" data-rimgdel="${i}" aria-label="Xóa ảnh ${i + 1}" style="position:absolute;top:2px;right:2px;padding:0 7px">×</button></span>`).join("") }
$("odtBody").onchange = async e => {
  const t = e.target; if (t.id !== "ri") return; const files = [...t.files]; t.value = "";
  for (const f of files) { if (retImgs.length >= 3) break; try { const u = await readImg(f); if (retImgs.length < 3) retImgs.push(u) } catch (x) { report(x) } } prevImgs()
};
$("odtBody").onclick = e => {
  const t = e.target.closest("button"); if (!t || !openOrder) return; const d = t.dataset, id = openOrder.id;
  const send = (path, body, errId, after) => once("order" + id, async () => {
    t.disabled = true;
    try { const r = await api("POST", `/api/orders/${id}/${path}`, body); after(); inDetail(r.order) } finally { t.disabled = false }
  },
    async x => { if (x.status === 409) { report(x); try { inDetail((await api("GET", "/api/orders/" + id)).order) } catch (y) { report(y) } } else showErr(errId, x.message) });
  if (d.edit) { editing = id; drawOrder() }
  else if (d.cancelEdit) { editing = ""; drawOrder() }
  else if (d.save) send("delivery", { name: $("en").value, phone: $("ep").value, address: $("ea").value }, "editErr", () => editing = "");
  else if (d.sim) demoPay(id, inDetail);
  else if (d.repay) payNow(id);
  else if (d.rstart) { retImgs = []; retForm = id; drawOrder() }
  else if (d.rcancel) { retForm = ""; drawOrder() }
  else if (d.simd != null) once("order" + id, async () => { await api("POST", `/api/demo/orders/${id}/delivered-ago`, { days: +d.simd }); inDetail((await api("GET", "/api/orders/" + id)).order) });
  else if (d.rimgdel != null) { retImgs.splice(+d.rimgdel, 1); prevImgs() }
  else if (d.rsubmit) send("return", { reason: $("rr").value, note: $("rn").value, images: retImgs, account: $("ra") ? $("ra").value : "" }, "rErr", () => { retForm = ""; retImgs = [] });
  else if (d.shipstart) { shipForm = id; drawOrder() }
  else if (d.shipcancel) { shipForm = ""; drawOrder() }
  else if (d.shipsubmit) send("return/shipment", { carrier: $("sc").value, date: $("sd").value, slot: $("ss").value, from: $("sf").value, phone: $("sp").value, waybill: $("sw").value }, "sErr", () => shipForm = "")
};
$("seeLast").onclick = () => { fromAcct = false; viewOrder(lastId) };

/* ===== Trang tài khoản: 5 biểu tượng tiến độ đơn hàng ===== */
const TABS = [["pay", "💳", "Chờ thanh toán"], ["ship", "📦", "Chờ giao hàng"], ["recv", "🚚", "Chờ nhận hàng"], ["rev", "⭐", "Đánh giá"], ["ret", "↩️", "Trả hàng / Hoàn tiền"]];
let myOrders = [];
function reviewForm(o) { return `<div class="err" id="rvErr" role="alert" hidden></div><label for="rvS">Chấm sao</label><select id="rvS" style="width:100%"><option value="5">★★★★★ Rất hài lòng</option><option value="4">★★★★ Hài lòng</option><option value="3">★★★ Bình thường</option><option value="2">★★ Chưa hài lòng</option><option value="1">★ Rất tệ</option></select><label for="rvT">Nhận xét</label><input type="text" id="rvT" maxlength="200" placeholder="Chia sẻ trải nghiệm của bạn (tối thiểu 5 ký tự)"><div class="tools" style="margin:10px 0"><button class="btn" data-rvsend="${o.id}">Gửi đánh giá</button><button class="btn alt" data-rvcancel="1">Hủy</button></div>` }
function acCard(o) {
  const k = acTab === "all" ? o.tab : acTab;
  const prog = k === "ret" && o.ret ? (o.ret.rej ? [] : RSTEPS.map((_, i) => i <= o.ret.st)) : STEPS.map((_, i) => i <= o.st);
  const acts = [`<button class="btn alt" data-acview="${o.id}">Xem chi tiết</button>`];
  if (k === "pay") acts.push(ownerPayButtons(o, "data-acsim"));
  if ((k === "ship" || k === "pay") && o.canCancel) acts.push(`<button class="btn alt" data-accancel="${o.id}">Hủy đơn</button>`);
  if (k === "rev") acts.push(`<button class="btn" data-acrev="${o.id}">Đánh giá</button>`);
  return `<div class="panel" style="margin-bottom:12px"><div class="line"><strong>${esc(o.id)}</strong><span>${money(o.total)}</span></div>
  <p class="spec">${o.items.map(i => esc(i.n) + " × " + i.q).join(", ")}</p>
  <div class="mini" title="Tiến độ">${prog.map(on => `<i class="${on ? "on" : ""}"></i>`).join("")}</div>
  <p class="spec"><b>${o.cx ? "Đã hủy" : STEPS[o.st]}</b> · đặt lúc ${when(o.createdAt)}</p>
  ${etaHtml(o)}${payHtml(o)}${retBadge(o)}${rvForm === o.id ? reviewForm(o) : ""}<div class="tools">${acts.join(" ")}</div></div>`
}
function drawAcct() {
  const L = myOrders, cnt = {}; L.forEach(o => { if (o.tab) cnt[o.tab] = (cnt[o.tab] || 0) + 1 });
  const dn = session.fullName || session.name; $("avatar").textContent = dn[0].toUpperCase(); $("acName").textContent = dn;
  $("acSub").textContent = (isAdmin() ? "Quản trị viên" : "Khách hàng") + " · " + L.length + " đơn hàng";
  $("ticons").innerHTML = TABS.map(([k, ic, lb]) => `<button class="tic" data-tab="${k}" aria-pressed="${acTab === k}"><span class="ic">${ic}</span>${cnt[k] ? `<span class="bd">${cnt[k]}</span>` : ""}<span>${lb}</span></button>`).join("");
  const T = acTab === "all" ? ["all", "🧾", "Tất cả đơn hàng"] : TABS.find(t => t[0] === acTab);
  $("allOrd").textContent = isAdmin() ? "Quản lý tất cả đơn hàng ›" : "Xem tất cả ›";
  if (!T) { $("acList").innerHTML = ""; return }
  const rows = acTab === "all" ? L : L.filter(o => o.tab === acTab);
  $("acList").innerHTML = `<h3 style="margin:0 0 10px">${T[1]} ${T[2]} (${rows.length})</h3>` + (rows.length ? rows.map(acCard).join("") : `<p class="spec">Không có đơn hàng nào ở mục này.</p>`)
}
async function openAcct(tab) {
  if (!session) return; if (tab !== undefined) acTab = tab; rvForm = ""; drawAcct(); show("vAcct"); const seq = navSeq;
  try { myOrders = (await api("GET", "/api/orders?scope=mine")).orders; if (seq === navSeq) drawAcct(); refreshNotif() } catch (e) { report(e) }
}
const inAcct = o => { const i = myOrders.findIndex(x => x.id === o.id); if (i >= 0) myOrders[i] = o; drawAcct(); refreshNotif() };
$("ticons").onclick = e => { const b = e.target.closest("[data-tab]"); if (b) { acTab = acTab === b.dataset.tab ? "" : b.dataset.tab; rvForm = ""; drawAcct() } };
$("acList").onclick = e => {
  const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
  if (d.acview) { fromAcct = true; viewOrder(d.acview) }
  else if (d.acsim) demoPay(d.acsim, inAcct);
  else if (d.repay) payNow(d.repay);
  else if (d.accancel) { if (confirm("Bạn chắc chắn muốn hủy đơn này?")) orderAction(d.accancel, "cancel", {}, inAcct) }
  else if (d.acrev) { rvForm = d.acrev; drawAcct() }
  else if (d.rvcancel) { rvForm = ""; drawAcct() }
  else if (d.rvsend) once("order" + d.rvsend, async () => { const r = await api("POST", `/api/orders/${d.rvsend}/review`, { rating: +$("rvS").value, text: $("rvT").value }); rvForm = ""; inAcct(r.order) }, x => showErr("rvErr", x.message))
};
$("acctBtn").onclick = () => openAcct();
$("bAcct").onclick = goShop; $("bOrd").onclick = () => openAcct();
$("ordBtn").onclick = openOrders;
$("allOrd").onclick = () => { if (isAdmin()) openOrders(); else { acTab = "all"; rvForm = ""; drawAcct() } };
$("track").onclick = () => { if (isAdmin()) openOrders(); else openAcct("all") };
/* Trang tài khoản: bỏ nút Đăng xuất (vẫn còn nút Đăng xuất ở trang Thông tin tài khoản) */
{
  const b = $("acLogout"), card = b.closest(".panel");
  if (card && card.textContent.trim() === b.textContent.trim()) card.style.display = "none";
  else b.style.display = "none";
}

/* ===== Thông tin tài khoản ===== */
function drawProf() {
  $("pfUser").value = session.name; $("pfName").value = session.fullName; $("pfPhone").value = session.phone; $("pfEmail").value = session.email; $("pfAddr").value = session.address;
  ["pfMsg", "pfErr", "pwMsg"].forEach(i => $(i).hidden = true); closePw()
}
function closePw() { $("pwForm").hidden = true; $("pwOpen").hidden = false; $("pwErr").hidden = true;["pwOld", "pwNew", "pwNew2"].forEach(i => $(i).value = "") }
async function openProf() { if (!session) return; drawProf(); show("vProf") }
$("hello").style.cursor = "pointer"; $("hello").onclick = openProf;
$("acCard").onclick = openProf; $("acCard").onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openProf() } };
$("pwOpen").onclick = () => { $("pwForm").hidden = false; $("pwOpen").hidden = true; $("pwMsg").hidden = true; $("pwOld").focus() };
$("pwCancel").onclick = closePw;
$("pfSave").onclick = () => once("profile", async () => {
  $("pfMsg").hidden = true;
  const d = await api("PUT", "/api/me/profile", { fullName: $("pfName").value, phone: $("pfPhone").value, email: $("pfEmail").value, address: $("pfAddr").value });
  session = d.user; $("pfErr").hidden = true; $("hello").textContent = "Xin chào, " + (session.fullName || session.name);
  $("pfMsg").textContent = "Đã lưu thông tin. Họ tên, số điện thoại và địa chỉ sẽ được điền sẵn khi thanh toán."; $("pfMsg").hidden = false
}, e => showErr("pfErr", e.message));
$("pwSave").onclick = () => once("password", async () => {
  $("pwMsg").hidden = true;
  await api("POST", "/api/me/password", { oldPassword: $("pwOld").value, password: $("pwNew").value, password2: $("pwNew2").value });
  closePw(); $("pwMsg").textContent = "Đã đổi mật khẩu thành công. Lần đăng nhập sau hãy dùng mật khẩu mới."; $("pwMsg").hidden = false
}, e => showErr("pwErr", e.message));
$("swAcc").onclick = () => once("switch", async () => { await api("POST", "/api/auth/logout"); resetSession(); show("vLogin"); $("lu").focus() });
$("swReg").onclick = () => once("switch", async () => { await api("POST", "/api/auth/logout"); resetSession(); show("vReg") });
$("bProf").onclick = () => openAcct();
/* Nút #pfLogout được xử lý bằng delegated click listener ở đầu file. */
$("swAcc").style.display = "none"; $("swReg").style.display = "none";
const pfCard = $("swAcc").closest(".panel");
$("pfSave").after($("pfLogout"));
$("pfLogout").style.marginLeft = "10px";
if (pfCard && !pfCard.contains($("pfSave"))) pfCard.style.display = "none";

/* ===== Ẩn/hiện mật khẩu, quên mật khẩu bằng OTP ===== */
function hidePw() { ["lp", "rp", "rp2", "fpNew", "fpNew2"].forEach(i => $(i).type = "password"); document.querySelectorAll("[data-eye]").forEach(b => b.textContent = "👁 Hiện mật khẩu"); $("loginOk").hidden = true }
document.addEventListener("click", e => {
  const b = e.target.closest("[data-eye]"); if (!b) return; const ids = b.dataset.eye.split(","), on = $(ids[0]).type === "password";
  ids.forEach(i => $(i).type = on ? "text" : "password"); b.textContent = on ? "🙈 Ẩn mật khẩu" : "👁 Hiện mật khẩu"
});
let fp = { channel: "phone", contact: "", token: "" }, fpTimer = null;
function fpStep(n) { ["fp1", "fp2", "fp3"].forEach((id, i) => $(id).hidden = i + 1 !== n);["fpErr1", "fpErr2", "fpErr3"].forEach(i => $(i).hidden = true) }
function setCh(c) { fp.channel = c; $("chPhone").setAttribute("aria-pressed", c === "phone"); $("chMail").setAttribute("aria-pressed", c === "mail"); $("fpContactLb").textContent = c === "phone" ? "Số điện thoại đã đăng ký" : "Gmail đã đăng ký"; $("fpContact").placeholder = c === "phone" ? "0901234567" : "ten@gmail.com" }
function openForgot() {
  clearInterval(fpTimer); fp = { channel: "phone", contact: "", token: "" };["fpContact", "fpOtp", "fpNew", "fpNew2"].forEach(i => $(i).value = "");
  const ch = CFG.otpChannels; $("chPhone").hidden = !ch.includes("phone"); $("chMail").hidden = !ch.includes("mail"); setCh(ch[0] || "phone"); fpStep(1); $("fpSend").disabled = !ch.length; show("vForgot");
  if (!ch.length) showErr("fpErr1", "Chức năng gửi mã OTP chưa sẵn sàng. Vui lòng liên hệ cửa hàng để được hỗ trợ.")
}
function startCd(sec) { clearInterval(fpTimer); const t0 = Date.now(), f = () => { const l = sec - Math.floor((Date.now() - t0) / 1000); $("fpResend").disabled = l > 0; $("fpCd").textContent = l > 0 ? "(gửi lại sau " + l + " giây)" : ""; if (l <= 0) clearInterval(fpTimer) }; f(); fpTimer = setInterval(f, 1000) }
function sendOtp(resend) {
  once("otp", async () => {
    const contact = resend ? fp.contact : $("fpContact").value;
    const d = await api("POST", "/api/auth/forgot/send", { channel: fp.channel, contact }); fp.contact = contact; fp.token = "";
    $("fpSent").textContent = "Nếu thông tin trùng khớp, mã OTP đã được gửi tới " + d.masked + ". Mã có hiệu lực 5 phút.";
    $("fpDemo").hidden = !CFG.demo;
    if (CFG.demo) $("fpDemo").innerHTML = d.demoOtp ? `<b>Chế độ thử</b>: mã OTP là <b>${esc(d.demoOtp)}</b>. Khi chạy chính thức, mã chỉ gửi qua SMS hoặc Gmail.` : `<span class="spec">Chế độ thử: không gửi mã vì chưa có tài khoản nào dùng thông tin này.</span>`;
    fpStep(2); $("fpOtp").value = ""; startCd(d.resendIn); $("fpOtp").focus()
  }, e => showErr(resend ? "fpErr2" : "fpErr1", e.message))
}
$("toForgot").onclick = openForgot; $("bForgot").onclick = () => { clearInterval(fpTimer); show("vLogin") };
$("chPhone").onclick = () => setCh("phone"); $("chMail").onclick = () => setCh("mail"); $("fpSend").onclick = () => sendOtp(false); $("fpResend").onclick = () => sendOtp(true);
$("fpVerify").onclick = () => once("otpVerify", async () => {
  const d = await api("POST", "/api/auth/forgot/verify", { channel: fp.channel, contact: fp.contact, code: $("fpOtp").value.trim() });
  fp.token = d.resetToken; clearInterval(fpTimer); fpStep(3)
}, e => showErr("fpErr2", e.message));
$("fpSave").onclick = () => once("otpReset", async () => {
  const d = await api("POST", "/api/auth/forgot/reset", { channel: fp.channel, contact: fp.contact, resetToken: fp.token, password: $("fpNew").value, password2: $("fpNew2").value });
  fp.token = ""; show("vLogin"); $("lu").value = d.username; $("lp").value = ""; $("loginErr").hidden = true; $("loginOk").textContent = "Đã đặt lại mật khẩu. Hãy đăng nhập bằng mật khẩu mới."; $("loginOk").hidden = false
}, e => showErr("fpErr3", e.message));

/* Đổi tên nhãn ở giỏ hàng và thanh toán */
function renameLabels() {
  for (const id of ["vCart", "vPay"]) {
    const w = document.createTreeWalker($(id), NodeFilter.SHOW_TEXT);
    for (let n; (n = w.nextNode());) n.nodeValue = n.nodeValue.replace("Tạm tính", "Tổng tiền hàng").replace("Thành tiền", "Tổng thanh toán");
  }
}
renameLabels();
/* ===== Khởi động ===== */
function applyConfig() {
  // Các vùng tài khoản demo là tùy chọn; thiếu phần tử không được làm dừng tải trang.
  const demoAccountsEl = $("demoAccounts");
  if (demoAccountsEl) demoAccountsEl.hidden = !CFG.demo;
  const bkDemoEl = $("bkDemo");
  if (bkDemoEl) bkDemoEl.hidden = !CFG.demo;
  $("ac").innerHTML = CFG.categories.map(c => `<option>${esc(c)}</option>`).join("");
  $("pmBank").hidden = !CFG.payMethods.includes("bank"); $("pmCard").hidden = !CFG.payMethods.includes("card");
  if (CFG.bank) { $("bkName").textContent = CFG.bank.name; $("bkNum").textContent = CFG.bank.account; $("bkHolder").textContent = CFG.bank.holder }
  $("hotSales").parentElement.hidden = !(CFG.hotlineSales || CFG.hotlineWarranty);
  $("hotSales").textContent = CFG.hotlineSales ? "Mua hàng: " + CFG.hotlineSales : ""; $("hotWarranty").textContent = CFG.hotlineWarranty ? "Bảo hành: " + CFG.hotlineWarranty : "";
  $("footPay").textContent = CFG.payMethods.map(m => ({ cod: "COD", bank: "Chuyển khoản", card: "Thẻ qua VNPAY" }[m])).join(" · ");
  $("footNote").textContent = CFG.demo ? "Đang chạy ở chế độ thử, không dùng để bán hàng thật." : "© TechShop"
}
async function init() {
  try {
    CFG = await api("GET", "/api/config"); applyConfig();
    const d = await api("GET", "/api/me"), back = new URLSearchParams(location.search), pay = back.get("pay"), order = back.get("order");
    if (pay) history.replaceState(null, "", location.pathname);
    if (!d.user) { session = null; await goShop(); return }
    session = d.user; setNotif(d.notifications); await loadCart();
    if (pay && order) {
      await loadProducts(); fromAcct = true; await viewOrder(order);
      alert(pay === "ok" ? "VNPAY báo thanh toán thành công. Trạng thái đơn sẽ cập nhật trong giây lát." : "Thanh toán chưa thành công. Bạn có thể bấm \"Thanh toán ngay\" để thử lại trước hạn.")
    }
    else await goShop()
  }
  catch (e) { if (!e.handled) { showErr("netErr", e.message); console.error(e) } }
}
init();
