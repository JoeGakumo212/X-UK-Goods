const CART_KEY = "joethuku_cart";
const WISH_KEY = "joethuku_wish";
const TOKEN_KEY = "joethuku_token";

function readList(key) {
  try {
    const value = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

function writeList(key, value) {
  localStorage.setItem(key, JSON.stringify(value));
  refreshCounts();
}

function token() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

function money(value) {
  return `KES ${Number(value).toLocaleString("en-KE")}`;
}

function friendlyPhone(value) {
  const digits = String(value || "").replace(/\D/g, "");
  if (digits.startsWith("254") && digits.length === 12) {
    const local = `0${digits.slice(3)}`;
    return `${local.slice(0, 4)} ${local.slice(4, 7)} ${local.slice(7)}`;
  }
  if (digits.length === 10 && digits.startsWith("0")) {
    return `${digits.slice(0, 4)} ${digits.slice(4, 7)} ${digits.slice(7)}`;
  }
  return String(value || "");
}

function displayLogin(email) {
  if (!email) return "";
  if (email === "joe@joethuku.ke") return "joe";
  return email;
}

function initialsFromName(name) {
  const parts = String(name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!parts.length) return "JT";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

function setProfileAvatar(user) {
  const initials = document.getElementById("profile-avatar");
  const image = document.getElementById("profile-avatar-img");
  const remove = document.getElementById("avatar-remove");
  if (!initials || !image) return;
  const src = user.avatar || "";
  if (src) {
    image.src = src;
    image.alt = user.full_name || "Profile photo";
    image.hidden = false;
    initials.hidden = true;
    if (remove) remove.hidden = false;
  } else {
    image.removeAttribute("src");
    image.alt = "";
    image.hidden = true;
    initials.hidden = false;
    initials.textContent = initialsFromName(user.full_name);
    if (remove) remove.hidden = true;
  }
}

function fillDeskProfile(user) {
  const hello = document.getElementById("profile-hello");
  const role = document.getElementById("profile-role");
  const login = document.getElementById("profile-login");
  if (hello) hello.textContent = user.full_name || "Profile";
  if (role) role.textContent = user.role || "staff";
  if (login) login.textContent = user.email || "";
  setProfileAvatar(user);
  const profileForm = document.getElementById("profile-form");
  if (!profileForm) return;
  profileForm.full_name.value = user.full_name || "";
  profileForm.email.value = displayLogin(user.email);
  profileForm.phone.value = friendlyPhone(user.phone);
}

function toast(message) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.hidden = false;
  el.textContent = message;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    el.hidden = true;
  }, 2400);
}

function refreshCounts() {
  const cart = readList(CART_KEY);
  const wish = readList(WISH_KEY);
  const cartCount = cart.reduce((sum, item) => sum + item.qty, 0);
  const cartEl = document.getElementById("cart-count");
  const wishEl = document.getElementById("wish-count");
  if (cartEl) cartEl.textContent = String(cartCount);
  if (wishEl) wishEl.textContent = String(wish.length);
}

function addCart(slug, qty) {
  const cart = readList(CART_KEY);
  const found = cart.find((item) => item.slug === slug);
  if (found) found.qty = Math.min(10, found.qty + qty);
  else cart.push({ slug, qty });
  writeList(CART_KEY, cart);
  toast("Added to cart");
}

function toggleWish(slug) {
  const wish = readList(WISH_KEY);
  const next = wish.includes(slug) ? wish.filter((item) => item !== slug) : [...wish, slug];
  writeList(WISH_KEY, next);
  toast(next.includes(slug) ? "Saved" : "Removed from wishlist");
}

async function catalog() {
  const response = await fetch("/api/catalog");
  if (!response.ok) throw new Error("Could not load the shop");
  return response.json();
}

function authHeaders() {
  const value = token();
  return value ? { Authorization: `Bearer ${value}` } : {};
}

async function renderCart() {
  const lines = document.getElementById("cart-lines");
  if (!lines) return;
  const cart = readList(CART_KEY);
  const empty = document.getElementById("cart-empty");
  const total = document.getElementById("cart-total");
  if (!cart.length) {
    lines.innerHTML = "";
    empty.hidden = false;
    total.hidden = true;
    return;
  }
  const data = await catalog();
  const bySlug = Object.fromEntries(data.products.map((product) => [product.slug, product]));
  let subtotal = 0;
  lines.innerHTML = "";
  cart.forEach((item) => {
    const product = bySlug[item.slug];
    const row = document.createElement("div");
    row.className = "line";
    if (!product) {
      row.textContent = "This item is no longer in the shop.";
    } else {
      subtotal += product.price_kes * item.qty;
      const name = document.createElement("div");
      const link = document.createElement("a");
      link.href = `/product/${product.slug}`;
      link.textContent = product.name;
      const meta = document.createElement("div");
      meta.textContent = `${money(product.price_kes)} each`;
      name.append(link, meta);
      const controls = document.createElement("div");
      const input = document.createElement("input");
      input.className = "qty";
      input.type = "number";
      input.min = "1";
      input.max = "10";
      input.value = String(item.qty);
      input.addEventListener("change", () => {
        item.qty = Math.max(1, Math.min(10, Number(input.value) || 1));
        writeList(CART_KEY, cart);
        renderCart();
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove";
      remove.addEventListener("click", () => {
        writeList(CART_KEY, cart.filter((entry) => entry.slug !== item.slug));
        renderCart();
      });
      controls.append(input, remove);
      row.append(name, controls);
    }
    lines.append(row);
  });
  empty.hidden = true;
  total.hidden = false;
  document.getElementById("cart-subtotal").textContent = money(subtotal);
}

async function renderCheckout() {
  const form = document.getElementById("checkout-form");
  if (!form) return;
  const cart = readList(CART_KEY);
  const lines = document.getElementById("checkout-lines");
  if (!cart.length) {
    lines.textContent = "Your cart is empty.";
    return;
  }
  const data = await catalog();
  const bySlug = Object.fromEntries(data.products.map((product) => [product.slug, product]));
  let subtotal = 0;
  let count = 0;
  lines.innerHTML = "";
  cart.forEach((item) => {
    const product = bySlug[item.slug];
    if (!product) return;
    subtotal += product.price_kes * item.qty;
    count += item.qty;
    const row = document.createElement("div");
    row.className = "line";
    row.textContent = `${product.name} × ${item.qty}`;
    const price = document.createElement("strong");
    price.textContent = money(product.price_kes * item.qty);
    row.append(price);
    lines.append(row);
  });
  const zoneField = document.getElementById("zone-field");
  const addressField = document.getElementById("address-field");
  const fulfillment = () => form.querySelector('input[name="fulfillment"]:checked').value;

  async function refreshFee() {
    const zone = fulfillment() === "collection" ? "collection" : form.zone.value;
    zoneField.hidden = fulfillment() !== "delivery";
    addressField.hidden = fulfillment() !== "delivery";
    const response = await fetch(`/api/delivery-quote?zone=${encodeURIComponent(zone)}&items=${count}`);
    const quote = await response.json();
    const fee = quote.delivery_fee || 0;
    document.getElementById("checkout-subtotal").textContent = money(subtotal);
    document.getElementById("checkout-fee").textContent = money(fee);
    document.getElementById("checkout-total").textContent = money(subtotal + fee);
  }

  form.addEventListener("change", refreshFee);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(form).entries());
    body.fulfillment = fulfillment();
    body.zone = body.fulfillment === "collection" ? "collection" : body.zone;
    body.items = cart;
    const response = await fetch("/api/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(body),
    });
    const payload = await response.json();
    if (!response.ok) {
      toast(payload.detail || "Could not place the order");
      return;
    }
    writeList(CART_KEY, []);
    form.hidden = true;
    document.querySelector(".summary-panel").hidden = true;
    const done = document.getElementById("order-done");
    done.hidden = false;
    done.innerHTML = "";
    const title = document.createElement("h2");
    title.textContent = `Order ${payload.number}`;
    const copy = document.createElement("p");
    copy.textContent = payload.message;
    const total = document.createElement("p");
    total.textContent = `Total ${money(payload.total)}. Payment is awaiting confirmation from ${payload.mpesa_phone}.`;
    const link = document.createElement("a");
    link.href = `/track?number=${encodeURIComponent(payload.number)}&phone=${encodeURIComponent(body.phone)}`;
    link.textContent = "Track this order";
    done.append(title, copy, total, link);
  });
  refreshFee();
}

function renderTrack() {
  const form = document.getElementById("track-form");
  if (!form) return;
  const params = new URLSearchParams(location.search);
  if (params.get("number")) form.number.value = params.get("number");
  if (params.get("phone")) form.phone.value = params.get("phone");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const number = form.number.value.trim();
    const phone = form.phone.value.trim();
    const response = await fetch(`/api/orders/track?number=${encodeURIComponent(number)}&phone=${encodeURIComponent(phone)}`);
    const payload = await response.json();
    const box = document.getElementById("track-result");
    box.innerHTML = "";
    if (!response.ok) {
      box.className = "track-card track-missing";
      const kicker = document.createElement("p");
      kicker.className = "eyebrow";
      kicker.textContent = "Result";
      const heading = document.createElement("h2");
      heading.textContent = "Order not found";
      const copy = document.createElement("p");
      copy.textContent = payload.detail || "Check the order number and the phone on the order, then try again.";
      box.append(kicker, heading, copy);
      return;
    }
    box.className = "track-card track-found";
    const kicker = document.createElement("p");
    kicker.className = "eyebrow";
    kicker.textContent = "Result";
    const heading = document.createElement("h2");
    heading.textContent = payload.number;
    const status = document.createElement("p");
    status.className = "track-status";
    status.textContent = `${payload.status} · payment ${payload.payment_status}`;
    const total = document.createElement("p");
    total.textContent = `Total ${money(payload.total)}. Delivery fee ${money(payload.delivery_fee)}.`;
    const where = document.createElement("p");
    where.textContent = payload.fulfillment === "collection"
      ? "Collection at Kamangu–Gikambura Road, next to Shell Texco."
      : `Delivery: ${payload.zone_label}. ${payload.address}`;
    box.append(kicker, heading, status, total, where);
    payload.items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "line";
      row.textContent = `${item.name} × ${item.qty} · ${item.condition}`;
      box.append(row);
    });
  });
  if (params.get("number") && params.get("phone")) form.requestSubmit();
}

async function renderAccount() {
  const forms = document.getElementById("auth-forms");
  if (!forms) return;
  const home = document.getElementById("account-home");
  async function showHome() {
    const response = await fetch("/api/auth/me", { headers: authHeaders() });
    if (!response.ok) return;
    const user = await response.json();
    forms.hidden = true;
    home.hidden = false;
    document.getElementById("account-name").textContent = user.full_name;
    const profileForm = document.getElementById("account-profile-form");
    if (profileForm) {
      profileForm.full_name.value = user.full_name || "";
      profileForm.email.value = user.email || "";
      profileForm.phone.value = friendlyPhone(user.phone);
    }
    const orders = await fetch("/api/orders/mine", { headers: authHeaders() });
    const list = document.getElementById("my-orders");
    list.innerHTML = "";
    const rows = await orders.json();
    if (!rows.length) {
      list.textContent = "No orders on this account yet.";
      return;
    }
    rows.forEach((order) => {
      const row = document.createElement("div");
      row.className = "line";
      row.textContent = `${order.number} · ${order.status} · ${money(order.total)}`;
      list.append(row);
    });
  }
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const loginError = document.getElementById("login-error");
  const registerError = document.getElementById("register-error");

  function showFormError(node, message) {
    node.hidden = false;
    node.textContent = message;
  }

  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = button.parentElement.querySelector("input");
      const hidden = input.type === "password";
      input.type = hidden ? "text" : "password";
      button.textContent = hidden ? "Hide" : "Show";
    });
  });
  document.querySelector("[data-show-register]").addEventListener("click", () => {
    loginForm.hidden = true;
    registerForm.hidden = false;
    loginError.hidden = true;
  });
  document.querySelector("[data-show-login]").addEventListener("click", () => {
    registerForm.hidden = true;
    loginForm.hidden = false;
    registerError.hidden = true;
  });

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    loginError.hidden = true;
    const body = Object.fromEntries(new FormData(event.target).entries());
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json();
    if (!response.ok) {
      showFormError(loginError, payload.detail || "Could not sign in");
      return;
    }
    localStorage.setItem(TOKEN_KEY, payload.token);
    if (["admin", "manager", "cashier"].includes(payload.user.role)) location.href = "/admin";
    else showHome();
  });
  registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    registerError.hidden = true;
    const body = Object.fromEntries(new FormData(event.target).entries());
    const response = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json();
    if (!response.ok) {
      const detail = payload.detail;
      showFormError(registerError, typeof detail === "string" ? detail : "Could not register");
      return;
    }
    localStorage.setItem(TOKEN_KEY, payload.token);
    showHome();
  });
  document.getElementById("sign-out").addEventListener("click", () => {
    localStorage.removeItem(TOKEN_KEY);
    location.reload();
  });
  const accountProfile = document.getElementById("account-profile-form");
  if (accountProfile) {
    accountProfile.addEventListener("submit", async (event) => {
      event.preventDefault();
      const error = document.getElementById("account-profile-error");
      const ok = document.getElementById("account-profile-ok");
      error.hidden = true;
      ok.hidden = true;
      const body = Object.fromEntries(new FormData(accountProfile).entries());
      const response = await fetch("/api/auth/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify(body),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        error.hidden = false;
        error.textContent = typeof payload.detail === "string" ? payload.detail : "Could not save profile";
        return;
      }
      ok.hidden = false;
      ok.textContent = "Profile saved.";
      document.getElementById("account-name").textContent = payload.full_name;
      toast("Profile saved");
    });
  }
  const accountPassword = document.getElementById("account-password-form");
  if (accountPassword) {
    accountPassword.addEventListener("submit", async (event) => {
      event.preventDefault();
      const error = document.getElementById("account-password-error");
      const ok = document.getElementById("account-password-ok");
      error.hidden = true;
      ok.hidden = true;
      const body = Object.fromEntries(new FormData(accountPassword).entries());
      const response = await fetch("/api/auth/password", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify(body),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        error.hidden = false;
        error.textContent = typeof payload.detail === "string" ? payload.detail : "Could not update password";
        return;
      }
      accountPassword.reset();
      ok.hidden = false;
      ok.textContent = "Password updated.";
      toast("Password updated");
    });
  }
  if (token()) showHome();
}

const WISH_PAGE_SIZE = 12;
const CONDITION_LABELS = { new: "New", used: "Used", refurbished: "Refurbished", damaged: "Damaged" };
const AVAILABILITY_LABELS = {
  local: "Kenya · in the shop",
  on_order: "Kenya · on order from the UK",
};

function stockLabel(product) {
  const stock = Number(product.stock) || 0;
  if (product.availability === "on_order" && stock === 0) return "On order";
  if (stock === 0) return "Sold out";
  if (stock <= 2) return `Only ${stock} left`;
  if (product.availability === "on_order") return `${stock} available to order`;
  return `${stock} in the shop`;
}

function stockClass(product) {
  const stock = Number(product.stock) || 0;
  if (stock === 0 && product.availability !== "on_order") return "stock-out";
  if (product.availability === "on_order" && stock === 0) return "stock-order";
  if (stock <= 2) return "stock-low";
  return "stock-ok";
}

function productCard(product) {
  const card = document.createElement("article");
  card.className = "card";
  const photo = document.createElement("a");
  photo.className = "card-photo";
  photo.href = `/product/${product.slug}`;
  const img = document.createElement("img");
  img.src = product.image;
  img.alt = product.name;
  const pill = document.createElement("span");
  pill.className = `pill pill-${product.condition}`;
  pill.textContent = CONDITION_LABELS[product.condition] || product.condition;
  const view = document.createElement("span");
  view.className = "card-view";
  view.textContent = "View details";
  photo.append(img, pill, view);
  const body = document.createElement("div");
  body.className = "card-body";
  const eyebrow = document.createElement("p");
  eyebrow.className = "eyebrow";
  eyebrow.textContent = `${product.brand} · United Kingdom`;
  const title = document.createElement("h3");
  const titleLink = document.createElement("a");
  titleLink.href = photo.href;
  titleLink.textContent = product.name;
  title.append(titleLink);
  const summary = document.createElement("p");
  summary.className = "summary";
  summary.textContent = product.summary || "";
  const meta = document.createElement("p");
  meta.className = `stock-line ${stockClass(product)}`;
  meta.textContent = stockLabel(product);
  const row = document.createElement("div");
  row.className = "card-row";
  const price = document.createElement("strong");
  price.className = "price";
  price.textContent = money(product.price_kes);
  row.append(price);
  const soldOut = (Number(product.stock) || 0) === 0 && product.availability !== "on_order";
  if (soldOut) {
    const note = document.createElement("span");
    note.className = "sold-note";
    note.textContent = "Sold out";
    row.append(note);
  } else {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "card-add";
    button.textContent = "Add to cart";
    button.addEventListener("click", () => addCart(product.slug, 1));
    row.append(button);
  }
  body.append(eyebrow, title, summary, meta, row);
  card.append(photo, body);
  return card;
}

async function renderWishlist() {
  const box = document.getElementById("wish-lines");
  if (!box) return;
  const empty = document.getElementById("wish-empty");
  const pager = document.getElementById("wish-pager");
  const wish = readList(WISH_KEY);
  box.innerHTML = "";
  if (pager) {
    pager.innerHTML = "";
    pager.hidden = true;
  }
  if (!wish.length) {
    empty.hidden = false;
    return;
  }
  empty.hidden = true;
  const data = await catalog();
  const bySlug = Object.fromEntries(data.products.map((product) => [product.slug, product]));
  const saved = wish.map((slug) => bySlug[slug]).filter(Boolean);
  const pageCount = Math.max(1, Math.ceil(saved.length / WISH_PAGE_SIZE));
  let page = Math.min(pageCount, Math.max(1, Number(new URLSearchParams(location.search).get("page")) || 1));
  saved.slice((page - 1) * WISH_PAGE_SIZE, page * WISH_PAGE_SIZE).forEach((product) => {
    box.append(productCard(product));
  });
  if (!pager || pageCount < 2) return;
  pager.hidden = false;
  const go = (next) => {
    const url = new URL(location.href);
    if (next <= 1) url.searchParams.delete("page");
    else url.searchParams.set("page", String(next));
    history.replaceState(null, "", url);
    renderWishlist();
  };
  if (page > 1) {
    const prev = document.createElement("button");
    prev.type = "button";
    prev.textContent = "Previous";
    prev.addEventListener("click", () => go(page - 1));
    pager.append(prev);
  }
  for (let n = 1; n <= pageCount; n += 1) {
    const link = document.createElement("button");
    link.type = "button";
    link.textContent = String(n);
    if (n === page) link.className = "is-current";
    link.addEventListener("click", () => go(n));
    pager.append(link);
  }
  if (page < pageCount) {
    const next = document.createElement("button");
    next.type = "button";
    next.textContent = "Next";
    next.addEventListener("click", () => go(page + 1));
    pager.append(next);
  }
}

function cell(text) {
  const td = document.createElement("td");
  td.textContent = text;
  return td;
}

const STATUS_LABELS = {
  placed: "Placed",
  processing: "Processing",
  ready: "Ready",
  out_for_delivery: "Out for delivery",
  completed: "Completed",
  cancelled: "Cancelled",
};

const DESK_SECTIONS = ["overview", "orders", "products", "customers", "staff", "bulk", "agent", "profile"];
const STAFF_ROLES = ["admin", "manager", "cashier"];
const AGENT_HISTORY_KEY = "joethuku_agent_history";

function showDesk(name) {
  DESK_SECTIONS.forEach((key) => {
    const panel = document.getElementById(`desk-${key}`);
    if (panel) panel.hidden = key !== name;
  });
  document.querySelectorAll("[data-desk]").forEach((button) => {
    button.classList.toggle("is-current", button.dataset.desk === name);
  });
}

function applyDeskRole(role) {
  const cashier = role === "cashier";
  const products = document.querySelector('[data-desk="products"]');
  const customers = document.querySelector('[data-desk="customers"]');
  const staff = document.querySelector('[data-desk="staff"]');
  const bulk = document.querySelector('[data-desk="bulk"]');
  const agent = document.querySelector('[data-desk="agent"]');
  if (products) products.hidden = cashier;
  if (customers) customers.hidden = cashier;
  if (staff) staff.hidden = role !== "admin";
  if (bulk) bulk.hidden = cashier;
  if (agent) agent.hidden = cashier;
  if (cashier && (nameIsOpen("products") || nameIsOpen("customers") || nameIsOpen("staff") || nameIsOpen("bulk") || nameIsOpen("agent"))) showDesk("overview");
  if (role !== "admin" && nameIsOpen("staff")) showDesk("overview");
}

function readAgentHistory() {
  try {
    const value = JSON.parse(localStorage.getItem(AGENT_HISTORY_KEY) || "[]");
    return Array.isArray(value) ? value.filter((item) => item && (item.role === "user" || item.role === "assistant") && typeof item.content === "string") : [];
  } catch {
    return [];
  }
}

function writeAgentHistory(rows) {
  localStorage.setItem(AGENT_HISTORY_KEY, JSON.stringify(rows.slice(-20)));
}

function renderAgentMessages() {
  const box = document.getElementById("agent-messages");
  if (!box) return;
  const rows = readAgentHistory();
  box.replaceChildren();
  if (!rows.length) {
    const empty = document.createElement("p");
    empty.className = "auth-note";
    empty.textContent = "Try: “What is low on stock?” or upload a photo and ask for a briefing.";
    box.append(empty);
    return;
  }
  rows.forEach((item) => {
    const bubble = document.createElement("article");
    bubble.className = item.role === "user" ? "agent-bubble is-user" : "agent-bubble is-bot";
    const label = document.createElement("p");
    label.className = "eyebrow";
    label.textContent = item.role === "user" ? "You" : "Agent";
    const body = document.createElement("p");
    body.textContent = item.content;
    bubble.append(label, body);
    if (item.image) {
      const img = document.createElement("img");
      img.src = item.image;
      img.alt = "Uploaded product photo";
      bubble.append(img);
    }
    box.append(bubble);
  });
  box.scrollTop = box.scrollHeight;
}

async function refreshAgentStatus() {
  const status = document.getElementById("agent-status");
  if (!status) return;
  const response = await fetch("/api/admin/agent/status", { headers: authHeaders() });
  if (!response.ok) {
    status.textContent = "Agent status unavailable.";
    return;
  }
  const payload = await response.json();
  status.textContent = payload.ready
    ? `Ready · model ${payload.model}`
    : (payload.hint || "Add OPENAI_API_KEY to backend/.env");
}

function nameIsOpen(name) {
  const panel = document.getElementById(`desk-${name}`);
  return Boolean(panel && !panel.hidden);
}

function renderSalesChart(recent) {
  const box = document.getElementById("admin-chart");
  const latest = document.getElementById("admin-latest");
  if (!box || !latest) return;
  box.replaceChildren();
  latest.replaceChildren();
  if (!recent.length) {
    const empty = document.createElement("p");
    empty.className = "auth-note";
    empty.textContent = "No orders yet.";
    box.append(empty);
    const item = document.createElement("li");
    item.textContent = "New checkouts will show up here.";
    latest.append(item);
    return;
  }
  const max = Math.max(...recent.map((order) => order.total), 1);
  const bars = document.createElement("div");
  bars.className = "desk-bars";
  [...recent].reverse().forEach((order) => {
    const column = document.createElement("div");
    column.className = "desk-bar";
    const stem = document.createElement("span");
    stem.style.height = `${Math.max(18, Math.round((order.total / max) * 150))}px`;
    if (order.payment_status !== "received") stem.classList.add("is-waiting");
    stem.title = `${order.number} ${money(order.total)}`;
    const label = document.createElement("small");
    label.textContent = order.number.replace("JT-", "");
    column.append(stem, label);
    bars.append(column);
  });
  box.append(bars);
  recent.forEach((order) => {
    const item = document.createElement("li");
    const copy = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = order.number;
    const meta = document.createElement("span");
    meta.textContent = `${order.customer_name} · ${STATUS_LABELS[order.status] || order.status}`;
    copy.append(title, meta);
    const amount = document.createElement("b");
    amount.textContent = money(order.total);
    item.append(copy, amount);
    latest.append(item);
  });
}

async function patchAdmin(url, body) {
  const response = await fetch(url, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = document.getElementById("desk-error");
    if (error) {
      error.hidden = false;
      error.textContent = payload.detail || "Could not save that change";
    }
    return false;
  }
  const error = document.getElementById("desk-error");
  if (error) error.hidden = true;
  return true;
}

async function renderAdmin() {
  const gate = document.getElementById("admin-gate");
  if (!gate) return;
  const app = document.getElementById("admin-app");
  document.querySelectorAll("[data-desk]").forEach((button) => {
    button.addEventListener("click", () => showDesk(button.dataset.desk));
  });
  document.querySelectorAll("#admin-login [data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = button.parentElement.querySelector("input");
      const hidden = input.type === "password";
      input.type = hidden ? "text" : "password";
      button.textContent = hidden ? "Hide" : "Show";
    });
  });
  async function load() {
    const response = await fetch("/api/admin/summary", { headers: authHeaders() });
    if (!response.ok) {
      gate.hidden = false;
      app.hidden = true;
      if (response.status === 403) localStorage.removeItem(TOKEN_KEY);
      return;
    }
    gate.hidden = true;
    app.hidden = false;
    const summary = await response.json();
    applyDeskRole(summary.role);
    const summaryBox = document.getElementById("admin-summary");
    summaryBox.replaceChildren();
    [
      ["tone-orders", "Orders", String(summary.orders), "All checkouts"],
      ["tone-paid", "Revenue received", money(summary.revenue_kes), "Paid, not cancelled"],
      ["tone-wait", "Awaiting payment", String(summary.awaiting_orders), money(summary.awaiting_kes)],
      ["tone-low", "Low stock", String(summary.low_stock), "2 or fewer in the shop"],
    ].forEach(([tone, label, value, note]) => {
      const article = document.createElement("article");
      article.className = tone;
      const title = document.createElement("p");
      title.textContent = label;
      const strong = document.createElement("strong");
      strong.textContent = value;
      const caption = document.createElement("small");
      caption.textContent = note;
      article.append(title, strong, caption);
      summaryBox.append(article);
    });
    renderSalesChart(summary.recent || []);
    const orders = await (await fetch("/api/admin/orders", { headers: authHeaders() })).json();
    const orderTable = document.getElementById("admin-orders");
    const ordersEmpty = document.getElementById("orders-empty");
    orderTable.innerHTML = "";
    ordersEmpty.hidden = orders.length > 0;
    if (orders.length) {
      orderTable.innerHTML = "<tr><th>Order</th><th>Customer</th><th>Phone</th><th>Total</th><th>Fulfillment</th><th>Payment</th><th>Status</th></tr>";
    }
    orders.forEach((order) => {
      const tr = document.createElement("tr");
      tr.append(
        cell(order.number),
        cell(order.customer_name),
        cell(order.phone),
        cell(money(order.total)),
        cell(order.fulfillment === "collection" ? "Collection" : order.zone_label),
      );
      const pay = document.createElement("td");
      const paySelect = document.createElement("select");
      paySelect.setAttribute("aria-label", `Payment for ${order.number}`);
      ["awaiting", "received"].forEach((value) => {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = value === "received" ? "Received" : "Awaiting";
        option.selected = value === order.payment_status;
        paySelect.append(option);
      });
      paySelect.addEventListener("change", async () => {
        const ok = await patchAdmin(`/api/admin/orders/${order.number}`, { payment_status: paySelect.value });
        if (ok) load();
      });
      pay.append(paySelect);
      const status = document.createElement("td");
      const select = document.createElement("select");
      select.setAttribute("aria-label", `Status for ${order.number}`);
      Object.entries(STATUS_LABELS).forEach(([value, label]) => {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        option.selected = value === order.status;
        select.append(option);
      });
      select.addEventListener("change", async () => {
        const ok = await patchAdmin(`/api/admin/orders/${order.number}`, { status: select.value });
        if (ok) load();
      });
      status.append(select);
      tr.append(pay, status);
      orderTable.append(tr);
    });
    const catalogue = summary.role !== "cashier";
    const products = catalogue
      ? await (await fetch("/api/admin/products", { headers: authHeaders() })).json()
      : [];
    const productTable = document.getElementById("admin-products");
    const productsEmpty = document.getElementById("products-empty");
    productTable.innerHTML = "";
    productsEmpty.hidden = products.length > 0;
    if (products.length) {
      productTable.innerHTML = "<tr><th></th><th>Product</th><th>Condition</th><th>Price</th><th>Stock</th><th>On sale</th><th></th></tr>";
    }
    products.forEach((product) => {
      const tr = document.createElement("tr");
      const photo = document.createElement("td");
      const img = document.createElement("img");
      img.className = "product-mini";
      img.src = product.image;
      img.alt = "";
      photo.append(img);
      tr.append(photo, cell(product.name), cell(product.condition), cell(money(product.price_kes)));
      const stockCell = document.createElement("td");
      const stockWrap = document.createElement("div");
      stockWrap.className = "stock-edit";
      const stockInput = document.createElement("input");
      stockInput.type = "number";
      stockInput.min = "0";
      stockInput.value = String(product.stock);
      stockInput.setAttribute("aria-label", `Stock for ${product.name}`);
      const saveStock = document.createElement("button");
      saveStock.type = "button";
      saveStock.className = "tiny";
      saveStock.textContent = "Save";
      saveStock.addEventListener("click", async () => {
        const ok = await patchAdmin(`/api/admin/products/${product.slug}`, { stock: Number(stockInput.value) });
        if (ok) toast("Stock saved");
      });
      stockWrap.append(stockInput, saveStock);
      stockCell.append(stockWrap);
      const activeCell = document.createElement("td");
      const active = document.createElement("input");
      active.type = "checkbox";
      active.checked = product.is_active !== false;
      active.setAttribute("aria-label", `${product.name} on sale`);
      active.addEventListener("change", async () => {
        const ok = await patchAdmin(`/api/admin/products/${product.slug}`, { is_active: active.checked });
        if (!ok) active.checked = !active.checked;
      });
      activeCell.append(active);
      const action = document.createElement("td");
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "tiny";
      edit.textContent = "Edit";
      edit.addEventListener("click", () => {
        showDesk("products");
        fillProduct(product);
      });
      action.append(edit);
      tr.append(stockCell, activeCell, action);
      productTable.append(tr);
    });
    const customers = catalogue
      ? await (await fetch("/api/admin/customers", { headers: authHeaders() })).json()
      : [];
    const customerTable = document.getElementById("admin-customers");
    const customersEmpty = document.getElementById("customers-empty");
    customerTable.innerHTML = "";
    customersEmpty.hidden = customers.length > 0;
    if (customers.length) {
      customerTable.innerHTML = "<tr><th>Name</th><th>Email</th><th>Phone</th><th>Orders</th></tr>";
    }
    customers.forEach((customer) => {
      const tr = document.createElement("tr");
      tr.append(cell(customer.name), cell(customer.email || "—"), cell(customer.phone), cell(String(customer.orders)));
      customerTable.append(tr);
    });
    if (summary.role === "admin") {
      const staffRows = await (await fetch("/api/admin/staff", { headers: authHeaders() })).json();
      const staffTable = document.getElementById("admin-staff");
      const staffEmpty = document.getElementById("staff-empty");
      staffTable.innerHTML = "";
      staffEmpty.hidden = staffRows.length > 0;
      if (staffRows.length) {
        staffTable.innerHTML = "<tr><th>Name</th><th>Email</th><th>Phone</th><th>Role</th></tr>";
      }
      staffRows.forEach((member) => {
        const tr = document.createElement("tr");
        tr.append(cell(member.full_name), cell(member.email), cell(member.phone), cell(member.role));
        staffTable.append(tr);
      });
    }
    if (catalogue) refreshAgentStatus();
    const me = await fetch("/api/auth/me", { headers: authHeaders() });
    if (me.ok) fillDeskProfile(await me.json());
  }
  function fillProduct(product) {
    const form = document.getElementById("product-form");
    form.original_slug.value = product.slug;
    form.name.value = product.name;
    form.slug.value = product.slug;
    form.brand.value = product.brand;
    form.category_slug.value = product.category.slug;
    form.price_kes.value = product.price_kes;
    form.condition.value = product.condition;
    form.availability.value = product.availability;
    form.stock.value = product.stock;
    form.summary.value = product.summary;
    form.description.value = product.description;
    form.warranty.value = product.warranty;
    form.returns_note.value = product.returns_note;
    form.accessories.value = product.accessories;
    form.known_defects.value = product.known_defects;
    form.test_status.value = product.test_status;
    form.image.value = product.image;
    form.featured.checked = product.featured;
    document.getElementById("product-form-title").textContent = `Edit ${product.name}`;
    form.scrollIntoView();
  }
  document.getElementById("admin-login").addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.target).entries());
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json();
    const error = document.getElementById("admin-login-error");
    if (!response.ok || !STAFF_ROLES.includes(payload.user.role)) {
      error.hidden = false;
      error.textContent = payload.user && payload.user.role === "customer"
        ? "This desk is for staff. Customers sign in on the shop."
        : (payload.detail || "Staff sign-in failed");
      return;
    }
    localStorage.setItem(TOKEN_KEY, payload.token);
    load();
  });
  document.getElementById("admin-sign-out").addEventListener("click", () => {
    localStorage.removeItem(TOKEN_KEY);
    location.reload();
  });
  document.querySelectorAll("#desk-profile [data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = button.parentElement.querySelector("input");
      const hidden = input.type === "password";
      input.type = hidden ? "text" : "password";
      button.textContent = hidden ? "Hide" : "Show";
    });
  });
  const avatarInput = document.getElementById("avatar-input");
  const avatarError = document.getElementById("avatar-error");
  const avatarRemove = document.getElementById("avatar-remove");
  if (avatarInput) {
    avatarInput.addEventListener("change", async () => {
      const file = avatarInput.files && avatarInput.files[0];
      if (!file) return;
      if (avatarError) avatarError.hidden = true;
      const data = new FormData();
      data.append("file", file);
      const response = await fetch("/api/auth/avatar", {
        method: "POST",
        headers: authHeaders(),
        body: data,
      });
      const payload = await response.json().catch(() => ({}));
      avatarInput.value = "";
      if (!response.ok) {
        if (avatarError) {
          avatarError.hidden = false;
          avatarError.textContent = typeof payload.detail === "string" ? payload.detail : "Could not upload that photo";
        }
        return;
      }
      fillDeskProfile(payload);
      toast("Photo updated");
    });
  }
  if (avatarRemove) {
    avatarRemove.addEventListener("click", async () => {
      if (avatarError) avatarError.hidden = true;
      const response = await fetch("/api/auth/avatar", {
        method: "DELETE",
        headers: authHeaders(),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (avatarError) {
          avatarError.hidden = false;
          avatarError.textContent = typeof payload.detail === "string" ? payload.detail : "Could not remove that photo";
        }
        return;
      }
      fillDeskProfile(payload);
      toast("Photo removed");
    });
  }
  document.getElementById("profile-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    const error = document.getElementById("profile-error");
    const ok = document.getElementById("profile-ok");
    error.hidden = true;
    ok.hidden = true;
    const body = Object.fromEntries(new FormData(form).entries());
    const response = await fetch("/api/auth/me", {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      error.hidden = false;
      error.textContent = typeof payload.detail === "string" ? payload.detail : "Could not save your details";
      return;
    }
    ok.hidden = false;
    ok.textContent = "Profile updated successfully.";
    fillDeskProfile(payload);
    toast("Profile saved");
  });
  document.getElementById("password-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    const error = document.getElementById("password-error");
    const ok = document.getElementById("password-ok");
    error.hidden = true;
    ok.hidden = true;
    const body = Object.fromEntries(new FormData(form).entries());
    if (body.new_password !== body.confirm_password) {
      error.hidden = false;
      error.textContent = "The new passwords do not match";
      return;
    }
    delete body.confirm_password;
    const response = await fetch("/api/auth/password", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      error.hidden = false;
      error.textContent = typeof payload.detail === "string" ? payload.detail : "Could not update password";
      return;
    }
    form.reset();
    ok.hidden = false;
    ok.textContent = "Password updated successfully.";
    toast("Password updated");
  });
  document.getElementById("product-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    const body = Object.fromEntries(new FormData(form).entries());
    body.price_kes = Number(body.price_kes);
    body.stock = Number(body.stock);
    body.featured = form.featured.checked;
    body.is_active = true;
    const original = body.original_slug;
    delete body.original_slug;
    const response = await fetch(original ? `/api/admin/products/${original}` : "/api/admin/products", {
      method: original ? "PATCH" : "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(body),
    });
    const payload = await response.json();
    const formError = document.getElementById("product-form-error");
    if (!response.ok) {
      formError.hidden = false;
      formError.textContent = typeof payload.detail === "string" ? payload.detail : "Could not save the product";
      return;
    }
    formError.hidden = true;
    toast("Product saved");
    form.reset();
    form.original_slug.value = "";
    document.getElementById("product-form-title").textContent = "Add a product";
    load();
  });
  document.getElementById("staff-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    const body = Object.fromEntries(new FormData(form).entries());
    const response = await fetch("/api/admin/staff", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    const formError = document.getElementById("staff-form-error");
    if (!response.ok) {
      formError.hidden = false;
      formError.textContent = typeof payload.detail === "string" ? payload.detail : "Could not save that staff member";
      return;
    }
    formError.hidden = true;
    toast("Staff member saved");
    form.reset();
    showDesk("staff");
    load();
  });
  document.getElementById("template-download").addEventListener("click", async () => {
    const response = await fetch("/api/admin/products/template", { headers: authHeaders() });
    const error = document.getElementById("import-error");
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      error.hidden = false;
      error.textContent = payload.detail || "Could not download the example";
      return;
    }
    error.hidden = true;
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "joethuku-products.xlsx";
    link.click();
    URL.revokeObjectURL(url);
  });
  document.getElementById("import-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    const error = document.getElementById("import-error");
    const result = document.getElementById("import-result");
    const data = new FormData();
    const file = form.file.files[0];
    if (!file) return;
    data.append("file", file);
    const response = await fetch("/api/admin/products/import", {
      method: "POST",
      headers: authHeaders(),
      body: data,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      error.hidden = false;
      error.textContent = typeof payload.detail === "string" ? payload.detail : "Could not read that spreadsheet";
      return;
    }
    error.hidden = true;
    result.replaceChildren();
    const lead = document.createElement("p");
    lead.textContent = payload.added === 1 ? "Added 1 product." : `Added ${payload.added} products.`;
    result.append(lead);
    if (payload.failed && payload.failed.length) {
      const list = document.createElement("ul");
      payload.failed.forEach((row) => {
        const item = document.createElement("li");
        item.textContent = `Row ${row.row}: ${row.reason}`;
        list.append(item);
      });
      result.append(list);
    }
    form.reset();
    load();
  });
  const agentForm = document.getElementById("agent-form");
  if (agentForm) {
    renderAgentMessages();
    const previewWrap = document.getElementById("agent-preview-wrap");
    const preview = document.getElementById("agent-preview");
    agentForm.image.addEventListener("change", () => {
      const file = agentForm.image.files[0];
      if (!file) {
        previewWrap.hidden = true;
        preview.removeAttribute("src");
        return;
      }
      preview.src = URL.createObjectURL(file);
      previewWrap.hidden = false;
    });
    document.getElementById("agent-clear").addEventListener("click", () => {
      writeAgentHistory([]);
      renderAgentMessages();
      const error = document.getElementById("agent-error");
      if (error) error.hidden = true;
    });
    agentForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const error = document.getElementById("agent-error");
      const message = agentForm.message.value.trim();
      const file = agentForm.image.files[0];
      if (!message && !file) return;
      const history = readAgentHistory();
      const data = new FormData();
      data.append("message", message);
      data.append("history", JSON.stringify(history));
      if (file) data.append("image", file);
      const sendButton = agentForm.querySelector('button[type="submit"]');
      sendButton.disabled = true;
      error.hidden = true;
      const response = await fetch("/api/admin/agent/chat", {
        method: "POST",
        headers: authHeaders(),
        body: data,
      });
      const payload = await response.json().catch(() => ({}));
      sendButton.disabled = false;
      if (!response.ok) {
        error.hidden = false;
        error.textContent = typeof payload.detail === "string" ? payload.detail : "Agent could not reply";
        return;
      }
      const next = [
        ...history,
        {
          role: "user",
          content: message || "Brief this product photo",
          image: payload.image || "",
        },
        { role: "assistant", content: payload.reply || "Done." },
      ];
      writeAgentHistory(next);
      renderAgentMessages();
      agentForm.reset();
      previewWrap.hidden = true;
      preview.removeAttribute("src");
      const touchedStock = (payload.actions || []).some((action) => action.tool === "update_stock" || action.tool === "create_draft_product");
      if (touchedStock) load();
      else refreshAgentStatus();
    });
    document.querySelector('[data-desk="agent"]')?.addEventListener("click", () => {
      renderAgentMessages();
      refreshAgentStatus();
    });
  }
  if (token()) load();
}

document.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-nav-toggle]");
  if (toggle) document.querySelector(".nav").classList.toggle("open");
  const add = event.target.closest("[data-add-cart]");
  if (add) {
    const input = add.dataset.qtyInput ? document.getElementById(add.dataset.qtyInput) : null;
    const qty = input ? Math.max(1, Math.min(10, Number(input.value) || 1)) : 1;
    addCart(add.dataset.slug, qty);
  }
  const wish = event.target.closest("[data-wish]");
  if (wish) toggleWish(wish.dataset.slug);
});

refreshCounts();
renderCart();
renderCheckout();
renderTrack();
renderAccount();
renderWishlist();
renderAdmin();
