const LIMIT = 24;

const state = {
  offset: 0,
  total: 0,
};

const form = document.getElementById("filters-form");
const productsEl = document.getElementById("products");
const summaryEl = document.getElementById("summary");
const statusEl = document.getElementById("status");
const pageInfoEl = document.getElementById("page-info");
const prevBtn = document.getElementById("prev-btn");
const nextBtn = document.getElementById("next-btn");
const resetBtn = document.getElementById("reset-btn");
const assistantFormEl = document.getElementById("assistant-form");
const assistantQueryEl = document.getElementById("assistant-query");
const assistantSendBtn = document.getElementById("assistant-send-btn");
const assistantStatusEl = document.getElementById("assistant-status");
const assistantAnswerEl = document.getElementById("assistant-answer");
const assistantProductsEl = document.getElementById("assistant-products");
const authPanel = document.getElementById("auth-panel");
const guestInfo = document.getElementById("guest-info");
const userInfo = document.getElementById("user-info");
const userEmailDisplay = document.getElementById("user-email");
const logoutBtn = document.getElementById("logout-btn");

let authToken = localStorage.getItem("auth_token") || null;
let currentUser = localStorage.getItem("auth_email") || null;

function updateAuthUI() {
  if (!authPanel) return;

  const adminLinks = document.querySelectorAll(".admin-link");
  if (adminLinks.length > 0) {
    adminLinks.forEach(link => link.style.display = "none");
  }

  if (authToken) {
    if (guestInfo) guestInfo.style.display = "none";
    if (userInfo) userInfo.style.display = "flex";
    if (userEmailDisplay) userEmailDisplay.textContent = currentUser;

    try {
      const payload = JSON.parse(atob(authToken.split('.')[1]));
      if (payload.role === "admin" && adminLinks.length > 0) {
        adminLinks.forEach(link => link.style.display = "inline-block");        
      }
    } catch (e) {
      console.error("Error decoding token", e);
    }
  } else {
    if (guestInfo) guestInfo.style.display = "block";
    if (userInfo) userInfo.style.display = "none";
    if (userEmailDisplay) userEmailDisplay.textContent = "";
  }
}

function handleLogout(e) {
  if (e) e.preventDefault();
  authToken = null;
  currentUser = null;
  localStorage.removeItem("auth_token");
  localStorage.removeItem("auth_email");
  if (window.location.pathname.includes("account.html") || window.location.pathname.includes("admin.html")) {
    window.location.href = "/";
  } else {
    updateAuthUI();
  }
}

if (logoutBtn) {
  logoutBtn.addEventListener("click", handleLogout);
}
updateAuthUI();

// Make sure handle login logic etc sets authToken dynamically if it wasn't.    
window.addToFavorites = async function(listingId) {
  const targetPriceStr = prompt("Снижение до какой цены отслеживать? (Введите число):");
  if (!targetPriceStr) return;
  const targetPrice = parseFloat(targetPriceStr);
  
  if (isNaN(targetPrice)) {
    alert("Целевая цена должна быть корректным числом.");
    return;
  }

  try {
    const res = await fetch("/api/favorites", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${localStorage.getItem('auth_token')}`        
      },
      body: JSON.stringify({ listing_id: listingId, target_price: targetPrice }),
    });
    if (!res.ok) {
      const errorData = await res.json();
      throw new Error(errorData.detail || "Не удалось добавить товар в избранное");
    }
    alert("Товар добавлен в избранное! Уведомление появится в Личном кабинете, когда цена упадет до указанного уровня.");
  } catch (err) {
    alert("Ошибка: " + err.message);
  }
};
function getMarketplaceLinks(item) {
  const map = item?.sourceMetadata?.marketplaceUrls || {};
  const links = [];
  for (const key of ["darwin", "enter", "bomba"]) {
    if (typeof map[key] === "string" && map[key].length > 0) {
      links.push({ source: key, url: map[key] });
    }
  }
  return links;
}

function renderProducts(items) {
  if (!items.length) {
    productsEl.innerHTML = '<p>No products found for selected filters.</p>';
    return;
  }

  productsEl.innerHTML = items
    .map((item) => {
      const imageUrl = typeof item.imageUrl === "string" ? item.imageUrl : "";
      const imageHtml = imageUrl
        ? `<img class="product-image" src="${imageUrl}" alt="${item.title || "Product"}" loading="lazy" referrerpolicy="no-referrer" />`
        : '<div class="product-image placeholder">No image</div>';

      return `
        <article class="card" style="cursor: pointer;" onclick="window.location.href='/product.html?id=${item.listingId}'">
          ${imageHtml}
          <h3>${item.title || "Untitled"}</h3>
          <p class="meta">${item.brand || "Unknown brand"} • ${item.category || "No category"}</p>
          <p class="meta">Source: ${item.source || "unknown"}</p>
          <p class="price">${item.price ?? "-"} ${item.currency || ""}</p> 
        </article>
      `;
    })
    .join("");
}

function fillSelect(selectId, values) {
  const select = document.getElementById(selectId);
  const current = select.value;
  select.innerHTML = '<option value="">All</option>';

  for (const item of values) {
    const option = document.createElement("option");
    option.value = item.value;
    option.textContent = `${item.value} (${item.count})`;
    select.appendChild(option);
  }

  if ([...select.options].some((o) => o.value === current)) {
    select.value = current;
  }
}

function renderAssistantProducts(items) {
  if (!assistantProductsEl) {
    return;
  }

  if (!items.length) {
    assistantProductsEl.innerHTML = "";
    return;
  }

  assistantProductsEl.innerHTML = items
    .map((item) => {
      const links = getMarketplaceLinks(item)
        .map((link) => `<a href="${link.url}" target="_blank" rel="noreferrer">${link.source}</a>`)
        .join("");

      return `
        <article class="assistant-card">
          <h4>${item.title || "Untitled"}</h4>
          <p class="meta">${item.brand || "Unknown brand"} • ${item.category || "No category"}</p>
          <p class="meta">${item.price ?? "-"} ${item.currency || ""} • ${item.source || "unknown"}</p>
          <div class="links">${links || ""}</div>
          <p class="reason">${item.scoreReason || "Matched your request"}</p>
        </article>
      `;
    })
    .join("");
}

async function askAssistant() {
  if (!assistantQueryEl || !assistantStatusEl || !assistantAnswerEl || !assistantProductsEl) {
    return;
  }

  const message = String(assistantQueryEl.value || "").trim();
  if (!message) {
    assistantStatusEl.textContent = "Please enter a request for recommendations.";
    return;
  }

  assistantStatusEl.textContent = "";
  assistantAnswerEl.textContent = "Thinking...";
  assistantProductsEl.innerHTML = "";

  try {
    const headers = { "Content-Type": "application/json" };
    if (authToken) {
      headers["Authorization"] = `Bearer ${authToken}`;
    }
    const res = await fetch("/api/assistant/recommend", {
      method: "POST",
      headers,
      body: JSON.stringify({
        message,
        limit: 6,
      }),
    });

    if (!res.ok) {
      const body = await res.text();
      let message = body || "Assistant request failed";
      try {
        const parsed = JSON.parse(body);
        if (parsed && typeof parsed.detail === "string") {
          message = parsed.detail;
        }
      } catch {
        // keep raw body text when response is not JSON
      }
      throw new Error(message);
    }

    const data = await res.json();
    assistantAnswerEl.textContent = data.answer || "No response.";
    renderAssistantProducts(data.recommendations || []);
  } catch (error) {
    assistantAnswerEl.textContent = "";
    assistantStatusEl.textContent = error instanceof Error ? error.message : "Unexpected assistant error";
  }
}

function buildQueryParams() {
  const data = new FormData(form);
  const params = new URLSearchParams();

  for (const [key, value] of data.entries()) {
    const normalized = String(value).trim();
    if (!normalized) continue;

    if (["has_darwin", "has_enter", "has_bomba"].includes(key)) {
      params.set(key, "true");
      continue;
    }
    params.set(key, normalized);
  }

  params.set("limit", String(LIMIT));
  params.set("offset", String(state.offset));
  return params;
}

async function fetchFilters() {
  const res = await fetch("/api/products/filters");
  if (!res.ok) throw new Error("Failed to load filters metadata");
  const data = await res.json();

  fillSelect("category", data.categories || []);
  fillSelect("brand", data.brands || []);
}

async function fetchProducts() {
  statusEl.textContent = "";
  summaryEl.textContent = "Loading…";

  const params = buildQueryParams();
  const res = await fetch(`/api/products?${params.toString()}`);
  if (!res.ok) {
    const body = await res.text();
    throw new Error(body || "Failed to load products");
  }

  const data = await res.json();
  const items = data.items || [];
  const total = data.pagination?.total || 0;

  state.total = total;

  renderProducts(items);
  summaryEl.textContent = `${total} products`;

  const page = Math.floor(state.offset / LIMIT) + 1;
  const totalPages = Math.max(1, Math.ceil(total / LIMIT));
  pageInfoEl.textContent = `Page ${page}/${totalPages}`;
  prevBtn.disabled = state.offset === 0;
  nextBtn.disabled = state.offset + LIMIT >= total;
}

async function refreshAll() {
  try {
    await fetchFilters();
    await fetchProducts();
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unexpected error";
    statusEl.textContent = message;
    summaryEl.textContent = "Failed to load";
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  state.offset = 0;
  await fetchProducts();
});

resetBtn.addEventListener("click", async () => {
  form.reset();
  document.getElementById("sort").value = "updated_desc";
  state.offset = 0;
  await refreshAll();
});

prevBtn.addEventListener("click", async () => {
  if (state.offset === 0) return;
  state.offset = Math.max(0, state.offset - LIMIT);
  await fetchProducts();
});

nextBtn.addEventListener("click", async () => {
  if (state.offset + LIMIT >= state.total) return;
  state.offset += LIMIT;
  await fetchProducts();
});

if (assistantFormEl) {
  assistantFormEl.addEventListener("submit", async (event) => {
    event.preventDefault();
    await askAssistant();
  });
}

if (assistantSendBtn) {
  assistantSendBtn.addEventListener("click", async (event) => {
    event.preventDefault();
    await askAssistant();
  });
}

if (assistantQueryEl) {
  assistantQueryEl.addEventListener("keydown", async (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      await askAssistant();
    }
  });
}

refreshAll();
