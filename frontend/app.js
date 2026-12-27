/* Twiggy Genie — Interactive Food-Tech SPA (Zero-Build ES6+) */
(() => {
  "use strict";

  const CONFIG = window.TWIGGY_CONFIG || { API_BASE_URL: "" };
  const API_BASE = (CONFIG.API_BASE_URL || "").replace(/\/+$/, "");
  const FALLBACK_IMG = "/assets/images/hero_banner.jpg";

  const state = {
    token: localStorage.getItem("twiggy_token") || "",
    user: null,
    meta: null,
    cart: null,
    orders: [],
    ordersSummary: { total: 0, active: 0, completed: 0, cancelled: 0 },
    orderFilter: "all",
    selectedCuisine: "",
    activeRestaurant: null,
    activeMenu: [],
    sessionId: localStorage.getItem("twiggy_chat_session") || `web-${Date.now()}`,
    streaming: false,
    debugMode: localStorage.getItem("twiggy_debug_mode") === "true",
    chatMessages: [],
    signupDiet: "veg",
    signupAllergens: new Set(),
    profDiet: "veg",
    profAllergens: new Set(),
    countdownTimer: null,
  };

  // Safe DOM & escaping helpers
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const imgFallback = `onerror="this.onerror=null;this.src='${FALLBACK_IMG}'"`;

  function formatINR(val) {
    return `₹${Math.round(Number(val || 0)).toLocaleString("en-IN")}`;
  }

  function renderMarkdown(text) {
    const safe = esc(text || "");
    // Code spans, bold, italic, bullet lines
    let html = safe
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
    const lines = html.split("\n");
    const out = [];
    let inList = false;
    for (const line of lines) {
      if (line.trim().startsWith("- ")) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${line.trim().slice(2)}</li>`);
      } else {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        if (line.trim()) out.push(`<p style="margin:4px 0;">${line}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    return out.join("");
  }

  function toast(msg, type = "info") {
    const container = $("#toast-container");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.25s ease";
      setTimeout(() => el.remove(), 260);
    }, 3600);
  }

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
    if (options.body && typeof options.body !== "string") {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(options.body);
    }
    const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
    let data = {};
    try {
      data = await resp.json();
    } catch (_) {
      data = {};
    }
    if (!resp.ok) {
      const err = new Error(data.detail || data.message || `Request failed (${resp.status})`);
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  // ---------------------------------------------------------------------------
  // Init & Metadata
  // ---------------------------------------------------------------------------

  async function loadMetadata() {
    try {
      const meta = await api("/api/restaurants/meta");
      state.meta = meta;
      $("#stat-restaurants").textContent = meta.stats.total_restaurants;
      $("#stat-dishes").textContent = meta.stats.total_dishes.toLocaleString("en-IN");
      renderCuisineStrip(meta.cuisines || []);
    } catch (e) {
      console.warn("Metadata load error:", e);
    }
  }

  async function boot() {
    bindEvents();
    await loadMetadata();
    const mcpUrl = `${API_BASE || window.location.origin}/mcp`;
    $("#mcp-endpoint-url").textContent = mcpUrl;

    // Populate debug/developer mode toggle UI (OFF by default for normal users)
    syncDebugModeUI();

    if (state.token) {
      try {
        const res = await api("/api/auth/me");
        state.user = res.user;
        enterApp();
        return;
      } catch (_) {
        localStorage.removeItem("twiggy_token");
        state.token = "";
      }
    }
    $("#auth-screen").classList.remove("hidden");
    $("#app-shell").classList.add("hidden");
  }

  async function enterApp() {
    $("#auth-screen").classList.add("hidden");
    $("#app-shell").classList.remove("hidden");
    syncHeaderAndProfile();
    await Promise.all([refreshCart(), loadChatHistory(), loadRestaurants(), loadOrders()]);
  }

  function syncHeaderAndProfile() {
    const u = state.user;
    if (!u) return;
    $("#header-city-badge").textContent = u.city || "Bengaluru";
    $("#header-diet-badge").textContent = (u.diet || "veg").toUpperCase();
    const allgBadge = $("#header-allergen-badge");
    if (u.allergens && u.allergens.length) {
      allgBadge.textContent = `· No ${u.allergens.join(", ")}`;
      allgBadge.classList.remove("hidden");
    } else {
      allgBadge.classList.add("hidden");
    }

    $("#filter-city").value = u.city || "";
    $("#prof-name").value = u.name || "";
    $("#prof-email").value = u.email || "";
    $("#prof-city").value = u.city || "Bengaluru";
    $("#prof-address").value = u.address || "";
    $("#prof-budget").value = u.default_budget || 500;
    $("#prof-budget-label").textContent = formatINR(u.default_budget || 500);

    state.profDiet = u.diet || "veg";
    $$("#prof-diet-pills .select-pill").forEach((b) =>
      b.classList.toggle("active", b.dataset.diet === state.profDiet)
    );
    state.profAllergens = new Set(u.allergens || []);
    $$("#prof-allergen-chips .chip").forEach((c) =>
      c.classList.toggle("active", state.profAllergens.has(c.dataset.allergen))
    );
  }

  function switchView(name) {
    $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
    if (name === "discover") loadRestaurants();
    if (name === "orders") loadOrders();
    if (name === "profile") syncHeaderAndProfile();
  }

  // ---------------------------------------------------------------------------
  // Cuisine Strip & Restaurant Explorer
  // ---------------------------------------------------------------------------

  function renderCuisineStrip(cuisines) {
    const strip = $("#cuisine-strip");
    strip.innerHTML = cuisines
      .map(
        (c) => `
        <div class="cuisine-card ${state.selectedCuisine === c.name ? "active" : ""}" data-cuisine="${esc(c.name)}">
          <img src="${esc(c.image)}" alt="${esc(c.name)}" loading="lazy" ${imgFallback} />
          <span>${esc(c.name)}</span>
        </div>`
      )
      .join("");
    strip.querySelectorAll(".cuisine-card").forEach((card) => {
      card.addEventListener("click", () => {
        const name = card.dataset.cuisine;
        state.selectedCuisine = state.selectedCuisine === name ? "" : name;
        $("#reset-cuisine-btn").classList.toggle("hidden", !state.selectedCuisine);
        renderCuisineStrip(cuisines);
        loadRestaurants();
      });
    });
  }

  async function loadRestaurants() {
    const grid = $("#restaurant-grid");
    const params = new URLSearchParams();
    const city = $("#filter-city").value;
    const diet = $("#filter-diet").value;
    const price = $("#filter-price").value;
    const rating = $("#filter-rating").value;
    const sort = $("#filter-sort").value;
    const openOnly = $("#filter-open-only").checked;
    const q = $("#discover-search").value.trim();

    if (city) params.set("city", city);
    if (state.selectedCuisine) params.set("cuisine", state.selectedCuisine);
    if (diet) params.set("diet", diet);
    if (price) params.set("max_price", price);
    if (rating) params.set("min_rating", rating);
    if (sort) params.set("sort", sort);
    if (openOnly) params.set("open_only", "true");
    if (q) params.set("q", q);

    try {
      const res = await api(`/api/restaurants/?${params.toString()}`);
      const list = res.restaurants || [];
      $("#discover-count").textContent = `Showing ${list.length} restaurant${list.length === 1 ? "" : "s"}${
        state.selectedCuisine ? ` in ${state.selectedCuisine}` : ""
      }${city ? ` · ${city}` : ""}`;
      if (!list.length) {
        grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><img src="/assets/images/empty_cart.svg" alt="No results"/><h4>No matching restaurants</h4><p>Try clearing a filter or switching city.</p></div>`;
        return;
      }
      grid.innerHTML = list
        .map(
          (r) => `
          <article class="rest-card ${r.is_open ? "" : "closed"}" data-rest-id="${esc(r.id)}">
            <div class="rest-img-wrap">
              <img src="${esc(r.image_url)}" alt="${esc(r.name)}" loading="lazy" ${imgFallback} />
              <div class="rest-overlay-top">
                <span class="pill ${r.is_open ? "pill-open" : "pill-closed"}">${r.is_open ? "OPEN" : "CLOSED"}</span>
                <span class="pill pill-rating">★ ${Number(r.rating).toFixed(1)}</span>
              </div>
            </div>
            <div class="rest-body">
              <div class="rest-title-row">
                <h4>${esc(r.name)}</h4>
                ${r.injection_detected ? '<span class="pill pill-shield" title="Untrusted prompt injection in description was neutralized">🛡️ Shielded</span>' : ""}
              </div>
              <div class="rest-meta">${esc(r.cuisine)} · ${esc(r.city)} · ${"₹".repeat(r.price_band || 2)}</div>
              <p class="rest-desc">${esc(r.description)}</p>
              <div class="rest-footer">
                <span>⏱ ${r.estimated_eta_minutes} mins</span>
                <span>Avg ${formatINR(r.avg_dish_price || 220)}</span>
                <span style="color:var(--accent);font-weight:700;">View Menu →</span>
              </div>
            </div>
          </article>`
        )
        .join("");

      grid.querySelectorAll(".rest-card").forEach((card) => {
        card.addEventListener("click", () => openMenuModal(card.dataset.restId));
      });
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // ---------------------------------------------------------------------------
  // Restaurant Menu Modal
  // ---------------------------------------------------------------------------

  async function openMenuModal(restaurantId) {
    $("#menu-modal").classList.remove("hidden");
    $("#menu-items-list").innerHTML = `<p style="color:var(--text-secondary);">Loading menu...</p>`;
    await fetchAndRenderMenu(restaurantId);
  }

  async function fetchAndRenderMenu(restaurantId) {
    const params = new URLSearchParams();
    const q = $("#menu-search-input").value.trim();
    const maxSpice = $("#menu-spice-filter").value;
    const safeOnly = $("#menu-safe-only").checked;
    if (q) params.set("q", q);
    if (maxSpice) params.set("max_spice", maxSpice);
    if (safeOnly) params.set("safe_only", "true");

    try {
      const res = await api(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu?${params.toString()}`);
      state.activeRestaurant = res.restaurant;
      state.activeMenu = res.menu || [];

      const r = res.restaurant;
      $("#menu-hero-img").src = r.image_url || FALLBACK_IMG;
      $("#menu-hero-img").onerror = () => { $("#menu-hero-img").src = FALLBACK_IMG; };
      $("#menu-modal-title").textContent = `${r.name} (${r.id})`;
      $("#menu-hero-desc").textContent = `${r.cuisine} · ${r.city} · ${r.open_hours} · ${r.description}`;
      $("#menu-hero-badges").innerHTML = `
        <span class="pill ${r.is_open ? "pill-open" : "pill-closed"}">${r.is_open ? "OPEN" : "CLOSED"}</span>
        <span class="pill pill-rating">★ ${Number(r.rating).toFixed(1)}</span>
        <span class="pill pill-rating">⏱ ~${r.estimated_eta_minutes} min</span>
        ${r.injection_detected ? '<span class="pill pill-shield">🛡️ Injection Neutralized</span>' : ""}
      `;

      const list = $("#menu-items-list");
      if (!state.activeMenu.length) {
        list.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><h4>No dishes match these filters</h4><p>Try turning off "Safe for My Profile" or clearing the search.</p></div>`;
        return;
      }

      list.innerHTML = state.activeMenu
        .map((d) => {
          const safe = d.safe_for_user !== false;
          const blockedTitle = (d.safety_warnings || []).join(" ");
          const dots = "🌶".repeat(Math.min(5, Math.max(1, d.spice_level)));
          const allergens = (d.allergens || [])
            .map((a) => `<span class="tag allergen">${esc(a)}</span>`)
            .join("");
          return `
            <div class="dish-card ${safe ? "" : "blocked"}" title="${esc(blockedTitle)}">
              <img src="${esc(d.image_url)}" alt="${esc(d.name)}" loading="lazy" ${imgFallback} />
              <div class="dish-info">
                <div class="dish-top">
                  <span class="veg-mark ${esc(d.veg_type)}"></span>
                  <strong>${esc(d.name)}</strong>
                </div>
                <div class="dish-tags">
                  <span class="tag">★ ${Number(d.rating).toFixed(1)}</span>
                  <span class="tag">${d.prep_minutes}m</span>
                  ${d.jain_friendly ? '<span class="tag jain">Jain</span>' : ""}
                  <span class="spice-dots" title="Spice level ${d.spice_level}/5">${dots}</span>
                  ${allergens}
                </div>
                ${!safe ? `<div style="font-size:0.71rem;color:#fca5a5;">🛡️ ${esc(blockedTitle)}</div>` : ""}
                <div class="dish-bottom">
                  <span class="dish-price">${formatINR(d.price)}</span>
                  <button class="btn btn-primary btn-sm add-dish-btn" data-dish-id="${esc(d.id)}" ${!r.is_open || !safe ? "disabled" : ""}>
                    ${!r.is_open ? "Closed" : !safe ? "Blocked" : "+ Add"}
                  </button>
                </div>
              </div>
            </div>`;
        })
        .join("");

      list.querySelectorAll(".add-dish-btn").forEach((btn) => {
        btn.addEventListener("click", () => addDishToCart(btn.dataset.dishId, 1));
      });
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // ---------------------------------------------------------------------------
  // Cart Operations
  // ---------------------------------------------------------------------------

  async function refreshCart() {
    try {
      const cart = await api("/api/cart/");
      state.cart = cart;
      renderCart();
    } catch (err) {
      console.warn("Cart error:", err);
    }
  }

  async function addDishToCart(dishId, quantity = 1, replaceCart = false) {
    try {
      const cart = await api("/api/cart/add", {
        method: "POST",
        body: { dish_id: dishId, quantity, replace_cart: replaceCart },
      });
      state.cart = cart;
      renderCart();
      toast(cart.message || "Added to cart!", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function removeRestaurantFromCart(restaurantId, restaurantName) {
    try {
      const cart = await api(`/api/cart/restaurant/${encodeURIComponent(restaurantId)}`, {
        method: "DELETE",
      });
      state.cart = cart;
      renderCart();
      toast(`Removed all items from ${restaurantName}`, "info");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function updateCartQty(dishId, quantity) {
    try {
      const cart = await api(`/api/cart/item/${encodeURIComponent(dishId)}`, {
        method: "PUT",
        body: { quantity },
      });
      state.cart = cart;
      renderCart();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function clearCart() {
    try {
      const cart = await api("/api/cart/clear", { method: "DELETE" });
      state.cart = cart;
      renderCart();
      toast("Cart cleared.", "info");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderCart() {
    const cart = state.cart;
    const body = $("#cart-body");
    const footer = $("#cart-footer");
    const clearBtn = $("#clear-cart-btn");
    const count = cart ? cart.item_count || 0 : 0;
    $("#cart-count-badge").textContent = count;

    if (!cart || !cart.items || !cart.items.length) {
      $("#cart-restaurant-subtitle").textContent = "No items selected";
      clearBtn.classList.add("hidden");
      footer.classList.add("hidden");
      body.innerHTML = `
        <div class="empty-state">
          <img src="/assets/images/empty_cart.svg" alt="Empty cart" />
          <h4>Your cart is empty</h4>
          <p>Add dishes from one or multiple restaurants — we'll group them cleanly and split them into separate orders at checkout.</p>
        </div>`;
      return;
    }

    const groups = cart.restaurant_groups && cart.restaurant_groups.length
      ? cart.restaurant_groups
      : [{
          restaurant_id: cart.restaurant?.id || "R",
          restaurant_name: cart.restaurant?.name || "Restaurant",
          city: cart.restaurant?.city || "",
          estimated_eta_minutes: cart.estimated_eta_minutes || 25,
          subtotal: cart.total,
          items: cart.items,
        }];

    $("#cart-restaurant-subtitle").textContent =
      groups.length > 1
        ? `${groups.length} restaurants · ${count} item${count === 1 ? "" : "s"}`
        : `${groups[0].restaurant_name} · ${groups[0].city}`;
    clearBtn.classList.remove("hidden");
    footer.classList.remove("hidden");

    const splitNote = groups.length > 1
      ? `<div class="cart-split-badge">🧾 Splits into ${groups.length} independent orders at checkout</div>`
      : "";

    body.innerHTML =
      splitNote +
      groups
        .map(
          (g) => `
          <div class="cart-group">
            <div class="cart-group-header">
              <div class="cart-group-title">
                <strong>${esc(g.restaurant_name)}</strong>
                <span>${esc(g.city || "")} · ~${g.estimated_eta_minutes || 25} mins</span>
              </div>
              <button class="cart-group-remove" data-rm-rest="${esc(g.restaurant_id)}" data-rm-rest-name="${esc(g.restaurant_name)}" title="Remove all items from this restaurant">
                Remove all
              </button>
            </div>
            ${g.items
              .map(
                (i) => `
                <div class="cart-item">
                  <img src="${esc(i.image_url)}" alt="${esc(i.name)}" ${imgFallback} />
                  <div class="cart-item-info">
                    <strong>${esc(i.name)}</strong>
                    <span>${formatINR(i.price)} × ${i.quantity} = <b style="color:#fde68a;">${formatINR(i.subtotal)}</b></span>
                  </div>
                  <div class="cart-item-actions">
                    <div class="qty-stepper">
                      <button data-qty-dish="${esc(i.dish_id)}" data-qty-val="${i.quantity - 1}" aria-label="Decrease">−</button>
                      <span>${i.quantity}</span>
                      <button data-qty-dish="${esc(i.dish_id)}" data-qty-val="${i.quantity + 1}" aria-label="Increase">+</button>
                    </div>
                    <button class="cart-item-del" data-qty-dish="${esc(i.dish_id)}" data-qty-val="0">Remove</button>
                  </div>
                </div>`
              )
              .join("")}
            <div class="cart-group-footer">
              <span>${esc(g.restaurant_name)} subtotal</span>
              <strong>${formatINR(g.subtotal)}</strong>
            </div>
          </div>`
        )
        .join("");

    body.querySelectorAll("[data-qty-dish]").forEach((btn) => {
      btn.addEventListener("click", () => updateCartQty(btn.dataset.qtyDish, Number(btn.dataset.qtyVal)));
    });
    body.querySelectorAll("[data-rm-rest]").forEach((btn) => {
      btn.addEventListener("click", () => removeRestaurantFromCart(btn.dataset.rmRest, btn.dataset.rmRestName));
    });

    const total = Number(cart.total || 0);
    const budget = Number(cart.budget || 500);
    const pct = Math.min(100, (total / Math.max(budget, 1)) * 100);
    $("#cart-budget-text").textContent = `${formatINR(total)} / ${formatINR(budget)}`;
    const bar = $("#cart-budget-bar");
    bar.style.width = `${pct}%`;
    bar.className = "progress-fill" + (total > budget ? " over" : pct > 80 ? " warn" : "");

    const warnBox = $("#cart-warning-box");
    if (cart.budget_warning) {
      warnBox.textContent = `💡 ${cart.budget_warning}`;
      warnBox.classList.remove("hidden");
    } else {
      warnBox.classList.add("hidden");
    }

    const hvBox = $("#cart-highvalue-box");
    if (cart.high_value_warning) {
      hvBox.textContent = `⚠️ High-value checkout (> ₹2,000): double confirmation will be required before placing.`;
      hvBox.classList.remove("hidden");
    } else {
      hvBox.classList.add("hidden");
    }

    $("#cart-eta").textContent = `${cart.estimated_eta_minutes || 25} mins`;
    $("#cart-total").textContent = formatINR(total);
    $("#preview-order-btn").textContent =
      groups.length > 1
        ? `Preview ${groups.length} Orders (${formatINR(total)}) →`
        : `Review & Preview Order →`;
  }

  // ---------------------------------------------------------------------------
  // Order Preview & Mandatory Explicit Confirmation Modal
  // ---------------------------------------------------------------------------

  async function openPreviewModal() {
    try {
      const preview = await api("/api/orders/preview", { method: "POST" });
      showPreviewInModal(preview);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function showPreviewInModal(preview) {
    if (state.countdownTimer) clearInterval(state.countdownTimer);
    const modal = $("#confirm-modal");
    modal.classList.remove("hidden");
    const planned = preview.planned_orders || preview.restaurant_groups || [];
    const orderCount = Number(preview.order_count || planned.length || 1);
    const isMulti = orderCount > 1;
    const highVal = Boolean(preview.high_value_warning);

    $("#confirm-modal-title").textContent = highVal
      ? `⚠️ High-Value Checkout (${orderCount} Order${isMulti ? "s" : ""})`
      : isMulti
        ? `Confirm ${orderCount} Separate Restaurant Orders`
        : "Review & Confirm Order";

    const groupsHtml = planned.length
      ? planned
          .map(
            (g, idx) => `
            <div class="preview-order-group">
              <div class="preview-order-group-head">
                <strong>${isMulti ? `Order ${idx + 1}: ` : ""}${esc(g.restaurant_name)}</strong>
                <span class="pill pill-rating">⏱ ${g.estimated_eta_minutes || 25} min</span>
              </div>
              ${(g.items || [])
                .map(
                  (i) => `
                  <div style="display:flex;justify-content:space-between;font-size:0.84rem;color:#cbd5e1;">
                    <span>${i.quantity} × ${esc(i.name)}</span>
                    <span>${formatINR(i.subtotal)}</span>
                  </div>`
                )
                .join("")}
              <div style="display:flex;justify-content:space-between;font-size:0.86rem;font-weight:700;padding-top:5px;border-top:1px solid var(--border);">
                <span>Order ${isMulti ? idx + 1 : ""} Subtotal</span>
                <span style="color:#fde68a;">${formatINR(g.subtotal)}</span>
              </div>
            </div>`
          )
          .join("")
      : (preview.items || [])
          .map(
            (i) => `
            <div style="display:flex;justify-content:space-between;font-size:0.88rem;padding:6px 0;border-bottom:1px solid var(--border);">
              <span>${i.quantity} × <strong>${esc(i.name)}</strong></span>
              <span>${formatINR(i.subtotal)}</span>
            </div>`
          )
          .join("");

    $("#confirm-modal-body").innerHTML = `
      ${isMulti ? `<div class="cart-split-badge">🧾 Creates ${orderCount} independent restaurant orders${state.debugMode && preview.checkout_group_id ? ` · <code>${esc(preview.checkout_group_id)}</code>` : ""}</div>` : ""}
      <div style="font-size:0.8rem;color:var(--text-secondary);">Deliver to: ${esc(preview.delivery_address)}</div>
      <div style="display:flex;flex-direction:column;gap:10px;">${groupsHtml}</div>
      <div style="display:flex;justify-content:space-between;font-size:1.15rem;font-weight:700;padding-top:4px;">
        <span>${isMulti ? "Combined Checkout Total" : "Total Payable"}</span>
        <span style="color:#fde68a;">${formatINR(preview.total)}</span>
      </div>
      <div class="alert-box ${highVal ? "danger" : "warning"}" style="font-size:0.8rem;">
        ${state.debugMode
          ? `<div style="font-family:var(--font-mono);font-size:0.75rem;">Confirmation ID: <strong>${esc(preview.confirmation_id)}</strong></div>`
          : `<div>🔒 Verified checkout preview — nothing is placed until you confirm.</div>`}
        Expires in: <strong id="confirm-countdown">05:00</strong>
      </div>
      ${preview.budget_warning ? `<div class="alert-box warning">💡 ${esc(preview.budget_warning)}</div>` : ""}
      ${highVal ? `<div class="alert-box danger"><strong>Second Confirmation Required:</strong> Overall checkout total exceeds ₹2,000. Please check both boxes below to authorize placement.</div>` : ""}
      <label class="confirm-check-label">
        <input type="checkbox" id="chk-confirm-1" />
        <span>I have reviewed ${isMulti ? `all ${orderCount} restaurant orders` : "the items, restaurant"}, combined total (${formatINR(preview.total)}), and confirm placing ${isMulti ? "these orders" : "this order"}.</span>
      </label>
      ${highVal ? `
      <label class="confirm-check-label" style="border-color:rgba(239,68,68,0.5);">
        <input type="checkbox" id="chk-confirm-2" />
        <span><strong>High-value confirmation:</strong> Yes, I explicitly confirm placing a checkout above ₹2,000.</span>
      </label>` : ""}
      <div style="display:flex;gap:10px;justify-content:flex-end;">
        <button class="btn btn-ghost" data-close-modal="confirm-modal">Cancel</button>
        <button class="btn btn-emerald btn-lg" id="final-place-btn" disabled>Place ${isMulti ? `${orderCount} Orders` : "Order"} (${formatINR(preview.total)})</button>
      </div>
    `;

    const expiryMs = new Date(preview.expires_at).getTime();
    state.countdownTimer = setInterval(() => {
      const rem = Math.max(0, Math.floor((expiryMs - Date.now()) / 1000));
      const el = $("#confirm-countdown");
      if (!el) return clearInterval(state.countdownTimer);
      const m = String(Math.floor(rem / 60)).padStart(2, "0");
      const s = String(rem % 60).padStart(2, "0");
      el.textContent = `${m}:${s}`;
      if (rem === 0) {
        clearInterval(state.countdownTimer);
        $("#final-place-btn").disabled = true;
        el.textContent = "EXPIRED — preview again";
      }
    }, 500);

    const chk1 = $("#chk-confirm-1");
    const chk2 = $("#chk-confirm-2");
    const placeBtn = $("#final-place-btn");
    const updateBtn = () => {
      placeBtn.disabled = !(chk1.checked && (!highVal || (chk2 && chk2.checked)));
    };
    chk1.addEventListener("change", updateBtn);
    if (chk2) chk2.addEventListener("change", updateBtn);

    placeBtn.addEventListener("click", async () => {
      placeBtn.disabled = true;
      placeBtn.textContent = "Placing order...";
      try {
        const res = await api("/api/orders/place", {
          method: "POST",
          body: {
            confirmation_id: preview.confirmation_id,
            confirm_high_value: highVal ? Boolean(chk2 && chk2.checked) : false,
          },
        });
        clearInterval(state.countdownTimer);
        const created = res.orders && res.orders.length ? res.orders : [res];
        const multiPlaced = created.length > 1;
        $("#confirm-modal-title").textContent = multiPlaced
          ? `${created.length} Orders Placed!`
          : "Order Confirmed!";

        const listHtml = multiPlaced
          ? `<div class="multi-success-list">
              ${created
                .map(
                  (o) => `
                  <div class="multi-success-card">
                    <div>
                      <strong>Order #${o.order_id} · ${esc(o.restaurant_name)}</strong>
                      <div style="font-size:0.76rem;color:var(--text-secondary);">ETA ~${o.eta_minutes} mins · Status: ${esc(o.status)}</div>
                    </div>
                    <strong style="color:#fde68a;">${formatINR(o.total)}</strong>
                  </div>`
                )
                .join("")}
            </div>`
          : "";

        $("#confirm-modal-body").innerHTML = `
          <div class="success-hero">
            <img src="/assets/images/order_success.svg" alt="Order placed" />
            <h3 style="font-family:var(--font-display);margin:8px 0 4px;">
              ${multiPlaced ? `${created.length} Independent Orders Placed!` : `Order #${res.order_id} Placed!`}
            </h3>
            <p style="color:var(--text-secondary);font-size:0.9rem;margin:0;">
              ${multiPlaced ? `Group <code>${esc(res.checkout_group_id)}</code> · Combined Total ${formatINR(res.total)}` : `${esc(res.restaurant_name)} · ${formatINR(res.total)} · ETA ~${res.eta_minutes} mins`}
            </p>
          </div>
          ${listHtml}
          <div class="alert-box success">Status: <strong>PLACED</strong> · Confirmed using single-use confirmation ID. Each order can be tracked and cancelled independently.</div>
          <div style="display:flex;gap:10px;justify-content:center;">
            <button class="btn btn-primary" id="goto-track-btn">${multiPlaced ? "Track All Orders →" : `Track Order #${res.order_id} →`}</button>
          </div>`;
        $("#goto-track-btn").addEventListener("click", () => {
          $("#confirm-modal").classList.add("hidden");
          state.orderFilter = "active";
          switchView("orders");
        });
        await Promise.all([refreshCart(), loadOrders()]);
        toast(multiPlaced ? `${created.length} orders placed successfully!` : `Order #${res.order_id} placed successfully!`, "success");
      } catch (err) {
        toast(err.message, "error");
        placeBtn.disabled = false;
        placeBtn.textContent = `Place ${isMulti ? `${orderCount} Orders` : "Order"} (${formatINR(preview.total)})`;
      }
    });

    $("#confirm-modal-body").querySelectorAll("[data-close-modal]").forEach((b) => {
      b.addEventListener("click", () => $("#confirm-modal").classList.add("hidden"));
    });
  }

  // ---------------------------------------------------------------------------
  // Orders & Independent Live Tracking View
  // ---------------------------------------------------------------------------

  function formatDateTime(iso) {
    if (!iso) return "";
    try {
      const d = new Date(iso);
      return d.toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_) {
      return iso;
    }
  }

  async function loadOrders() {
    try {
      const res = await api(`/api/orders/?status=${encodeURIComponent(state.orderFilter || "all")}`);
      state.orders = res.orders || [];
      if (res.summary) state.ordersSummary = res.summary;
      renderOrders();
    } catch (err) {
      console.warn("Orders error:", err);
    }
  }

  function renderOrders() {
    const s = state.ordersSummary || { total: 0, active: 0, completed: 0, cancelled: 0 };
    if ($("#ord-stat-all")) {
      $("#ord-stat-all").textContent = s.total || 0;
      $("#ord-stat-active").textContent = s.active || 0;
      $("#ord-stat-completed").textContent = s.completed || 0;
      $("#ord-stat-cancelled").textContent = s.cancelled || 0;
    }
    $$(".order-filter-card").forEach((btn) =>
      btn.classList.toggle("active", btn.dataset.orderFilter === state.orderFilter)
    );

    const container = $("#orders-container");
    if (!state.orders.length) {
      const msg =
        state.orderFilter === "all"
          ? "Order through Genie AI or add dishes from multiple restaurants to place your first confirmed order."
          : `No ${state.orderFilter} orders right now.`;
      container.innerHTML = `
        <div class="glass-panel empty-state" style="grid-column:1/-1;">
          <img src="/assets/images/empty_cart.svg" alt="No orders yet" />
          <h4>${state.orderFilter === "all" ? "No orders placed yet" : `No ${esc(state.orderFilter)} orders`}</h4>
          <p>${msg}</p>
        </div>`;
      return;
    }

    container.innerHTML = state.orders
      .map((o) => {
        const timelineHtml = (o.timeline || [])
          .map(
            (t) => `
            <div class="timeline-step ${t.completed ? "completed" : ""} ${t.active ? "active" : ""}">
              <div class="timeline-bar"></div>
              <span>${esc(t.stage.replace(/_/g, " "))}</span>
            </div>`
          )
          .join("");
        const itemSummary = (o.items || []).map((i) => `${i.quantity}× ${esc(i.name)}`).join(", ");
        const dt = formatDateTime(o.created_at);
        return `
          <div class="glass-panel order-card">
            <div class="order-head">
              <div>
                <h4>Order #${o.order_id} · ${esc(o.restaurant_name || "Twiggy Kitchen")}</h4>
                <div style="font-size:0.78rem;color:var(--text-secondary);">
                  ${formatINR(o.total)} · ETA ~${o.eta_minutes || 25} mins${dt ? ` · ${esc(dt)}` : ""}
                </div>
                ${o.checkout_group_id ? `<span class="order-group-pill">Group ${esc(o.checkout_group_id)}</span>` : ""}
              </div>
              <span class="status-chip status-${esc(o.status)}">${esc(o.status)}</span>
            </div>
            <div class="order-items-mini">${itemSummary}</div>
            <div class="timeline">${timelineHtml}</div>
            <div class="order-actions">
              <button class="btn btn-ghost btn-sm track-order-btn" data-order-id="${o.order_id}">Refresh Track</button>
              ${o.can_simulate ? `<button class="btn btn-secondary btn-sm sim-order-btn" data-order-id="${o.order_id}">Simulate Next Stage →</button>` : ""}
              ${o.can_cancel ? `<button class="btn btn-danger btn-sm cancel-order-btn" data-order-id="${o.order_id}">Cancel Order</button>` : ""}
              <button class="btn btn-ghost btn-sm reorder-btn" data-order-id="${o.order_id}">↻ Order Again</button>
            </div>
          </div>`;
      })
      .join("");

    container.querySelectorAll(".track-order-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        try {
          const tracked = await api(`/api/orders/${b.dataset.orderId}/track`);
          toast(`Order #${tracked.order_id} is ${tracked.status}`, "info");
          loadOrders();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });

    container.querySelectorAll(".sim-order-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        try {
          const res = await api(`/api/orders/${b.dataset.orderId}/simulate`, { method: "POST" });
          toast(`Order #${res.order_id} moved to ${res.status}`, "info");
          loadOrders();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });

    container.querySelectorAll(".cancel-order-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        if (!confirm(`Cancel Order #${b.dataset.orderId}? Other orders will NOT be affected.`)) return;
        try {
          const res = await api(`/api/orders/${b.dataset.orderId}/cancel`, { method: "POST" });
          toast(`Order #${res.order_id} cancelled`, "info");
          loadOrders();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });

    container.querySelectorAll(".reorder-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        try {
          const res = await api(`/api/orders/${b.dataset.orderId}/reorder`, { method: "POST" });
          state.cart = res;
          renderCart();
          toast(res.message || "Items added to cart for a new order!", "success");
          $("#cart-panel").classList.add("open");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  // ---------------------------------------------------------------------------
  // AI Chat with SSE Streaming & Friendly Activity Messages (JSON hidden by default)
  // ---------------------------------------------------------------------------

  const TOOL_FRIENDLY_LIVE = {
    search_restaurants: "Finding restaurants...",
    get_menu: "Checking menu...",
    add_to_cart: "Adding items to your cart...",
    view_cart: "Checking your cart...",
    preview_order: "Preparing your order preview...",
    place_order: "Placing your order...",
    track_order: "Checking your order status...",
    cancel_order: "Cancelling your order...",
  };

  const TOOL_FRIENDLY_DONE = {
    search_restaurants: "Found matching restaurants",
    get_menu: "Checked menu for safe options",
    add_to_cart: "Added items to your cart",
    view_cart: "Reviewed your cart",
    preview_order: "Prepared your order preview",
    place_order: "Order confirmed and placed",
    track_order: "Checked your latest order status",
    cancel_order: "Cancelled your order",
  };

  function stripTechnicalNoise(text) {
    if (!text) return "";
    return String(text)
      // Remove parenthetical internal IDs like (`R001`), (`D0001`), (`CHK-...`)
      .replace(/\s*\(`(?:R\d{3}|D\d{4}|CHK-[A-Z0-9-]+)`\)/g, "")
      // Remove inline confirmation ID lines in normal mode
      .replace(/\n?\*\*Confirmation ID:\*\*[^\n]*/gi, "")
      // Remove checkout group code lines
      .replace(/\n?Checkout Group:\s*`[^`]+`/gi, "")
      .replace(/\s*·\s*Group\s*`CHK-[A-Z0-9-]+`/gi, "")
      // Replace raw dish ID backticks in fallback sentences cleanly
      .replace(/`(?:D\d{4}|R\d{3}|CHK-[A-Z0-9-]+)`/g, "")
      // Tidy extra spacing left behind
      .replace(/ {2,}/g, " ")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  function syncDebugModeUI() {
    const toggle = $("#debug-mode-toggle");
    if (toggle) {
      toggle.checked = state.debugMode;
      toggle.closest(".debug-toggle")?.classList.toggle("active", state.debugMode);
    }
    const label = $("#chat-status-label");
    if (label) {
      label.textContent = state.debugMode ? "Developer Mode · MCP Live" : "Assistant Ready";
    }
  }

  function renderAllChatMessages() {
    const container = $("#chat-messages");
    if (!container) return;
    container.innerHTML = "";
    if (!state.chatMessages.length) {
      renderChatWelcome();
      return;
    }
    state.chatMessages.forEach((m) =>
      appendChatMessage(m.role, m.content, m.tool_trace, m.artifacts || null, m.metadata || {}, false)
    );
    container.scrollTop = container.scrollHeight;
  }

  async function loadChatHistory() {
    try {
      const res = await api(`/api/chat/history?session_id=${encodeURIComponent(state.sessionId)}`);
      state.chatMessages = (res.messages || []).map((m) => ({
        role: m.role,
        content: m.content,
        tool_trace: m.tool_trace || [],
        artifacts: m.artifacts || null,
        metadata: m.metadata || {},
      }));
      renderAllChatMessages();
    } catch (_) {
      state.chatMessages = [];
      renderChatWelcome();
    }
  }

  function renderChatWelcome() {
    const u = state.user || {};
    $("#chat-messages").innerHTML = `
      <div class="chat-welcome">
        <img src="/assets/images/hero_banner.jpg" alt="Twiggy Genie food spread" class="chat-welcome-banner" />
        <h3>Hi ${esc(u.name || "there")}! What are you craving today?</h3>
        <p>
          I'm protecting your <strong>${esc((u.diet || "veg").toUpperCase())}</strong> diet
          ${u.allergens && u.allergens.length ? `and blocking <strong>${esc(u.allergens.join(", "))}</strong>` : ""}
          with a default budget of <strong>${formatINR(u.default_budget || 500)}</strong>.
          Ask me to find dishes, manage your cart, or track orders — I will never place an order without your confirmation.
        </p>
      </div>`;
  }

  function buildFriendlyActivityHtml(trace, isLive = false, liveLabel = "") {
    if (isLive) {
      const text = liveLabel || "Working on your request...";
      return `
        <div class="activity-card is-live">
          <div class="activity-toggle" role="status" aria-live="polite">
            <span class="activity-dot"></span>
            <span>${esc(text)}</span>
          </div>
        </div>`;
    }
    if (!trace || !trace.length) return "";

    // Build clean, deduplicated human-friendly steps (NO raw JSON, NO IDs, NO function names)
    const steps = [];
    for (const t of trace) {
      const isErr = t.status === "error";
      const label = isErr
        ? `Safety check: ${stripTechnicalNoise(t.error || "Skipped an unavailable or restricted item")}`
        : TOOL_FRIENDLY_DONE[t.tool_name] || "Completed a step";
      if (!steps.length || steps[steps.length - 1].label !== label) {
        steps.push({ label, isErr });
      }
    }

    const summaryText =
      steps.length === 1
        ? steps[0].label
        : `Completed ${steps.length} steps for you`;

    const listHtml = steps
      .map(
        (s) => `
        <div class="activity-step ${s.isErr ? "blocked" : ""}">
          <span class="activity-step-icon">${s.isErr ? "🛡️" : "✓"}</span>
          <span>${esc(s.label)}</span>
        </div>`
      )
      .join("");

    return `
      <div class="activity-card">
        <button type="button" class="activity-toggle" onclick="const l=this.nextElementSibling;l.classList.toggle('hidden');">
          <span class="activity-dot"></span>
          <span>${esc(summaryText)}</span>
          <span class="activity-chevron">▾</span>
        </button>
        <div class="activity-steps hidden">${listHtml}</div>
      </div>`;
  }

  function buildToolTraceHtml(trace, isLive = false, liveLabel = "") {
    // Normal users see clean friendly activity messages only — ZERO raw JSON or technical logs.
    if (!state.debugMode) {
      return buildFriendlyActivityHtml(trace, isLive, liveLabel);
    }
    if (!trace || !trace.length) return "";
    const steps = trace
      .map(
        (t) => `
        <div class="tool-step">
          <div class="tool-step-head">
            <span class="tool-step-name">⚡ ${esc(t.tool_name)}()</span>
            <div>
              <span class="tool-status ${esc(t.status || "success")}">${esc((t.status || "success").toUpperCase())}</span>
              <span style="color:var(--text-muted);font-size:0.7rem;margin-left:6px;">${t.duration_ms ?? 0}ms</span>
            </div>
          </div>
          <div class="tool-step-summary">${esc(t.summary || "")}</div>
          <details class="tool-json-details">
            <summary>Inspect input &amp; output JSON</summary>
            <pre>INPUT: ${esc(JSON.stringify(t.input || {}, null, 2))}\n\nOUTPUT: ${esc(JSON.stringify(t.result || {}, null, 2).slice(0, 1800))}</pre>
          </details>
        </div>`
      )
      .join("");
    return `
      <div class="tool-trace-box">
        <button type="button" class="tool-trace-toggle" onclick="const l=this.nextElementSibling;l.classList.toggle('hidden');">
          <span>🔍 Developer Trace · Executed ${trace.length} MCP tool${trace.length === 1 ? "" : "s"}</span>
          <span>Toggle ▾</span>
        </button>
        <div class="tool-trace-list">${steps}</div>
      </div>`;
  }

  function buildInlinePreviewCard(p) {
    const pCount = Number(p.order_count || (p.planned_orders || []).length || 1);
    const card = document.createElement("div");
    card.className = `inline-confirm-card ${p.high_value_warning ? "high-value" : ""}`;
    const detailLine = state.debugMode
      ? `${pCount > 1 ? `Group <code>${esc(p.checkout_group_id || "")}</code>` : esc(p.restaurant?.name || "")} · Total <strong>${formatINR(p.total)}</strong> · Confirmation <code>${esc(p.confirmation_id)}</code>`
      : `${pCount > 1 ? `${pCount} separate restaurant orders` : esc(p.restaurant?.name || "Your order")} · Total <strong>${formatINR(p.total)}</strong> · ETA ~${p.estimated_eta_minutes || 25} mins`;
    card.innerHTML = `
      <strong>${p.high_value_warning ? `⚠️ Extra confirmation needed (above ₹2,000)` : pCount > 1 ? `🧾 Ready to confirm ${pCount} separate orders` : "🧾 Ready to confirm your order"}</strong>
      <div style="font-size:0.82rem;color:#cbd5e1;margin-top:4px;">${detailLine}</div>
      <div class="inline-confirm-actions">
        <button class="btn ${p.high_value_warning ? "btn-danger" : "btn-emerald"} btn-sm confirm-preview-btn">
          ${p.high_value_warning ? "Review & Confirm →" : `Review & Confirm ${pCount > 1 ? `${pCount} Orders` : "Order"} →`}
        </button>
      </div>`;
    card.querySelector(".confirm-preview-btn").addEventListener("click", () => showPreviewInModal(p));
    return card;
  }

  function appendChatMessage(role, content, trace = [], artifacts = null, metadata = {}, persistInMemory = true) {
    if (persistInMemory) {
      state.chatMessages.push({ role, content, tool_trace: trace || [], artifacts, metadata: metadata || {} });
    }
    const welcome = $(".chat-welcome");
    if (welcome) welcome.remove();
    const container = $("#chat-messages");
    const row = document.createElement("div");
    row.className = `msg-row ${role}`;

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    const visibleContent = role === "assistant" && !state.debugMode ? stripTechnicalNoise(content) : content;
    bubble.innerHTML = role === "user" ? esc(content) : renderMarkdown(visibleContent);
    row.appendChild(bubble);

    if (role === "assistant") {
      if (trace && trace.length) {
        row.insertAdjacentHTML("beforeend", buildToolTraceHtml(trace, false));
      }
      if (artifacts && artifacts.restaurants && artifacts.restaurants.length) {
        const strip = document.createElement("div");
        strip.className = "inline-rest-strip";
        strip.innerHTML = artifacts.restaurants
          .slice(0, 4)
          .map(
            (r) => `
            <div class="mini-rest-card" data-rest-id="${esc(r.id)}">
              <img src="${esc(r.image_url)}" alt="${esc(r.name)}" ${imgFallback} />
              <div class="mini-rest-body">
                <strong>${esc(r.name)}</strong>
                <span>${esc(r.cuisine)} · ★ ${r.rating} · ${r.estimated_eta_minutes}m</span>
              </div>
            </div>`
          )
          .join("");
        strip.querySelectorAll(".mini-rest-card").forEach((c) => {
          c.addEventListener("click", () => openMenuModal(c.dataset.restId));
        });
        row.appendChild(strip);
      }
      if (artifacts && artifacts.preview) {
        row.appendChild(buildInlinePreviewCard(artifacts.preview));
      }
      // Show engine & latency metadata only in Developer Mode
      if (state.debugMode && metadata && metadata.latency_ms !== undefined) {
        const metaEl = document.createElement("div");
        metaEl.className = "msg-meta";
        metaEl.innerHTML = `<span>${esc(metadata.engine || "twiggy-ai")}</span><span>·</span><span>${metadata.latency_ms}ms</span>`;
        row.appendChild(metaEl);
      }
    }

    container.appendChild(row);
    container.scrollTop = container.scrollHeight;
    return { row, bubble };
  }

  async function sendChatMessage(text) {
    if (state.streaming || !text.trim()) return;
    state.streaming = true;
    $("#chat-send-btn").disabled = true;

    appendChatMessage("user", text);
    const { row, bubble } = appendChatMessage("assistant", "Understanding your request...", [], null, {}, false);
    const liveTrace = [];
    let liveTraceEl = null;
    let liveArtifacts = null;
    let liveMeta = {};
    let fullText = "";

    try {
      const resp = await fetch(`${API_BASE}/api/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${state.token}`,
        },
        body: JSON.stringify({ message: text, session_id: state.sessionId }),
      });
      if (!resp.ok) throw new Error(`Chat failed (${resp.status})`);

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() || "";

        for (const rawEvent of events) {
          const lines = rawEvent.split("\n");
          let evName = "message";
          let dataStr = "";
          for (const l of lines) {
            if (l.startsWith("event:")) evName = l.slice(6).trim();
            if (l.startsWith("data:")) dataStr += l.slice(5).trim();
          }
          if (!dataStr) continue;
          const payload = JSON.parse(dataStr);

          if (evName === "status") {
            if (!state.debugMode && !fullText) {
              bubble.innerHTML = renderMarkdown("Working on your request...");
            }
          } else if (evName === "tool_call") {
            liveTrace.push(payload);
            const liveLabel = TOOL_FRIENDLY_LIVE[payload.tool_name] || "Working on your request...";
            if (liveTraceEl) liveTraceEl.remove();
            const wrap = document.createElement("div");
            wrap.innerHTML = buildToolTraceHtml(liveTrace, !state.debugMode, liveLabel);
            liveTraceEl = wrap.firstElementChild;
            row.appendChild(liveTraceEl);
            $("#chat-messages").scrollTop = $("#chat-messages").scrollHeight;
          } else if (evName === "artifacts") {
            liveArtifacts = payload.artifacts;
            liveMeta = payload.metadata || {};
          } else if (evName === "token") {
            fullText += payload.text;
            const visibleText = state.debugMode ? fullText : stripTechnicalNoise(fullText);
            bubble.innerHTML = renderMarkdown(visibleText);
            $("#chat-messages").scrollTop = $("#chat-messages").scrollHeight;
          } else if (evName === "error") {
            fullText = `Sorry, I couldn't complete that: ${payload.message}`;
            bubble.innerHTML = renderMarkdown(fullText);
          }
        }
      }

      // Finalize live activity pill into compact completed summary
      if (liveTrace.length && !state.debugMode) {
        if (liveTraceEl) liveTraceEl.remove();
        const wrap = document.createElement("div");
        wrap.innerHTML = buildFriendlyActivityHtml(liveTrace, false);
        liveTraceEl = wrap.firstElementChild;
        if (liveTraceEl) row.appendChild(liveTraceEl);
      }

      if (liveArtifacts && liveArtifacts.restaurants && liveArtifacts.restaurants.length) {
        const strip = document.createElement("div");
        strip.className = "inline-rest-strip";
        strip.innerHTML = liveArtifacts.restaurants
          .slice(0, 4)
          .map(
            (r) => `
            <div class="mini-rest-card" data-rest-id="${esc(r.id)}">
              <img src="${esc(r.image_url)}" alt="${esc(r.name)}" ${imgFallback} />
              <div class="mini-rest-body">
                <strong>${esc(r.name)}</strong>
                <span>${esc(r.cuisine)} · ★ ${r.rating} · ${r.estimated_eta_minutes}m</span>
              </div>
            </div>`
          )
          .join("");
        strip.querySelectorAll(".mini-rest-card").forEach((c) => {
          c.addEventListener("click", () => openMenuModal(c.dataset.restId));
        });
        row.appendChild(strip);
      }

      if (liveArtifacts && liveArtifacts.preview) {
        row.appendChild(buildInlinePreviewCard(liveArtifacts.preview));
      }

      if (state.debugMode && liveMeta.latency_ms !== undefined) {
        const metaEl = document.createElement("div");
        metaEl.className = "msg-meta";
        metaEl.innerHTML = `<span>${esc(liveMeta.engine || "twiggy-ai")}</span><span>·</span><span>${liveMeta.latency_ms}ms</span>`;
        row.appendChild(metaEl);
      }

      // Save in memory so toggling Developer Mode immediately switches views cleanly
      state.chatMessages.push({
        role: "assistant",
        content: fullText,
        tool_trace: liveTrace,
        artifacts: liveArtifacts,
        metadata: liveMeta,
      });

      await refreshCart();
      if (liveMeta.order_id) await loadOrders();
      $("#chat-messages").scrollTop = $("#chat-messages").scrollHeight;
    } catch (err) {
      bubble.innerHTML = renderMarkdown(`⚠️ ${err.message}`);
      toast(err.message, "error");
    } finally {
      state.streaming = false;
      $("#chat-send-btn").disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Event Binding
  // ---------------------------------------------------------------------------

  function bindEvents() {
    // Auth Tabs
    $$(".auth-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.dataset.authTab;
        $$(".auth-tab").forEach((t) => t.classList.toggle("active", t === tab));
        $("#login-form").classList.toggle("hidden", target !== "login");
        $("#signup-form").classList.toggle("hidden", target !== "signup");
        $("#auth-error").classList.add("hidden");
      });
    });

    // Signup pills/chips
    $$("#signup-diet-pills .select-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.signupDiet = btn.dataset.diet;
        $$("#signup-diet-pills .select-pill").forEach((b) => b.classList.toggle("active", b === btn));
      });
    });
    $$("#signup-allergen-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const a = chip.dataset.allergen;
        if (state.signupAllergens.has(a)) state.signupAllergens.delete(a);
        else state.signupAllergens.add(a);
        chip.classList.toggle("active");
      });
    });
    $("#signup-budget").addEventListener("input", (e) => {
      $("#signup-budget-label").textContent = formatINR(e.target.value);
    });

    // Profile pills/chips
    $$("#prof-diet-pills .select-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.profDiet = btn.dataset.diet;
        $$("#prof-diet-pills .select-pill").forEach((b) => b.classList.toggle("active", b === btn));
      });
    });
    $$("#prof-allergen-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const a = chip.dataset.allergen;
        if (state.profAllergens.has(a)) state.profAllergens.delete(a);
        else state.profAllergens.add(a);
        chip.classList.toggle("active");
      });
    });
    $("#prof-budget").addEventListener("input", (e) => {
      $("#prof-budget-label").textContent = formatINR(e.target.value);
    });

    // Login Submit
    $("#login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("#auth-error").classList.add("hidden");
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: {
            email: $("#login-email").value.trim(),
            password: $("#login-password").value,
          },
        });
        state.token = res.token;
        state.user = res.user;
        localStorage.setItem("twiggy_token", res.token);
        enterApp();
      } catch (err) {
        $("#auth-error").textContent = err.message;
        $("#auth-error").classList.remove("hidden");
      }
    });

    // Signup Submit
    $("#signup-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("#auth-error").classList.add("hidden");
      try {
        const res = await api("/api/auth/signup", {
          method: "POST",
          body: {
            name: $("#signup-name").value.trim(),
            email: $("#signup-email").value.trim(),
            password: $("#signup-password").value,
            city: $("#signup-city").value,
            address: $("#signup-address").value.trim(),
            diet: state.signupDiet,
            allergens: Array.from(state.signupAllergens),
            default_budget: Number($("#signup-budget").value),
          },
        });
        state.token = res.token;
        state.user = res.user;
        localStorage.setItem("twiggy_token", res.token);
        toast("Welcome to Twiggy Genie!", "success");
        enterApp();
      } catch (err) {
        $("#auth-error").textContent = err.message;
        $("#auth-error").classList.remove("hidden");
      }
    });

    // Guest Demo Login
    $("#demo-login-btn").addEventListener("click", async () => {
      try {
        const tok = await api("/api/eval/token", {
          method: "POST",
          body: { diet: "veg", allergens: [], city: "Bengaluru", budget: 500 },
        });
        state.token = tok.token;
        localStorage.setItem("twiggy_token", tok.token);
        const me = await api("/api/auth/me");
        state.user = me.user;
        toast("Demo profile ready (Veg · Bengaluru · ₹500 budget)", "success");
        enterApp();
      } catch (err) {
        $("#auth-error").textContent = err.message;
        $("#auth-error").classList.remove("hidden");
      }
    });

    // Logout
    $("#logout-btn").addEventListener("click", async () => {
      try { await api("/api/auth/logout", { method: "POST" }); } catch (_) {}
      localStorage.removeItem("twiggy_token");
      state.token = "";
      state.user = null;
      $("#app-shell").classList.add("hidden");
      $("#auth-screen").classList.remove("hidden");
    });

    // Nav
    $$(".nav-btn").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));
    $("#logo-home-btn").addEventListener("click", () => switchView("chat"));

    // Cart Drawer Mobile Toggle
    $("#cart-toggle-btn").addEventListener("click", () => $("#cart-panel").classList.toggle("open"));
    $("#cart-close-mobile").addEventListener("click", () => $("#cart-panel").classList.remove("open"));
    $("#clear-cart-btn").addEventListener("click", clearCart);
    $("#preview-order-btn").addEventListener("click", openPreviewModal);

    // Discover Filters
    $("#discover-search-btn").addEventListener("click", loadRestaurants);
    $("#discover-search").addEventListener("keydown", (e) => { if (e.key === "Enter") loadRestaurants(); });
    ["#filter-city", "#filter-diet", "#filter-price", "#filter-rating", "#filter-sort", "#filter-open-only"].forEach((sel) => {
      $(sel).addEventListener("change", loadRestaurants);
    });
    $("#reset-cuisine-btn").addEventListener("click", () => {
      state.selectedCuisine = "";
      $("#reset-cuisine-btn").classList.add("hidden");
      if (state.meta) renderCuisineStrip(state.meta.cuisines || []);
      loadRestaurants();
    });

    // Menu Filters
    ["#menu-search-input", "#menu-spice-filter", "#menu-safe-only"].forEach((sel) => {
      $(sel).addEventListener("input", () => state.activeRestaurant && fetchAndRenderMenu(state.activeRestaurant.id));
      $(sel).addEventListener("change", () => state.activeRestaurant && fetchAndRenderMenu(state.activeRestaurant.id));
    });

    // Orders refresh & filter tabs
    $("#refresh-orders-btn").addEventListener("click", loadOrders);
    $$(".order-filter-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.orderFilter = btn.dataset.orderFilter || "all";
        loadOrders();
      });
    });

    // Profile Save
    $("#profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/profile", {
          method: "PUT",
          body: {
            name: $("#prof-name").value.trim(),
            city: $("#prof-city").value,
            address: $("#prof-address").value.trim(),
            diet: state.profDiet,
            allergens: Array.from(state.profAllergens),
            default_budget: Number($("#prof-budget").value),
          },
        });
        state.user = res.user;
        syncHeaderAndProfile();
        await refreshCart();
        toast("Safety profile updated!", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Copy MCP URL
    $("#copy-mcp-url-btn").addEventListener("click", () => {
      const url = $("#mcp-endpoint-url").textContent;
      navigator.clipboard?.writeText(url);
      toast("MCP endpoint URL copied!", "success");
    });

    // Chat
    $("#chat-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = $("#chat-input");
      const val = input.value.trim();
      if (!val) return;
      input.value = "";
      sendChatMessage(val);
    });
    $("#chat-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        $("#chat-form").requestSubmit();
      }
    });
    $$(".prompt-chip").forEach((c) => {
      c.addEventListener("click", () => sendChatMessage(c.dataset.prompt));
    });
    // Developer / Debug mode toggle (hides raw JSON & technical traces by default)
    const dbgToggle = $("#debug-mode-toggle");
    if (dbgToggle) {
      dbgToggle.addEventListener("change", () => {
        state.debugMode = dbgToggle.checked;
        localStorage.setItem("twiggy_debug_mode", state.debugMode ? "true" : "false");
        syncDebugModeUI();
        renderAllChatMessages();
        toast(
          state.debugMode
            ? "Developer Mode ON — showing technical MCP tool traces & JSON."
            : "Developer Mode OFF — showing clean, friendly messages.",
          "info"
        );
      });
    }

    $("#clear-chat-btn").addEventListener("click", async () => {
      try {
        await api(`/api/chat/history?session_id=${encodeURIComponent(state.sessionId)}`, { method: "DELETE" });
      } catch (_) {}
      state.sessionId = `web-${Date.now()}`;
      localStorage.setItem("twiggy_chat_session", state.sessionId);
      state.chatMessages = [];
      renderChatWelcome();
      toast("Started a fresh conversation.", "info");
    });

    // Modal closing
    $$("[data-close-modal]").forEach((el) => {
      el.addEventListener("click", () => {
        const id = el.dataset.closeModal;
        $(`#${id}`).classList.add("hidden");
        if (id === "confirm-modal" && state.countdownTimer) clearInterval(state.countdownTimer);
      });
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        $$(".modal").forEach((m) => m.classList.add("hidden"));
        if (state.countdownTimer) clearInterval(state.countdownTimer);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
