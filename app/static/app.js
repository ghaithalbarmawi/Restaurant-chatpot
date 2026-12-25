(() => {
  const EMOJI = [
    [/biryani|pulao|rice/i, "🍛"],
    [/karahi|curry|handi|qorma|nihari/i, "🥘"],
    [/bbq|tikka|kebab|boti|platter/i, "🍢"],
    [/burger|zinger/i, "🍔"],
    [/pizza/i, "🍕"],
    [/pasta/i, "🍝"],
    [/shake|lassi|drink|chai|tea|coffee/i, "🥤"],
    [/naan|roti|paratha/i, "🫓"],
  ];

  const DELIVERY_AREAS = {
    "PECHS": 100,
    "Shahrah-e-Faisal": 100,
    "Tariq Road": 100,
    "Bahadurabad": 100,
    "Clifton": 150,
    "DHA Phase 1-2": 150,
    "Saddar": 120,
  };
  const FREE_DELIVERY_THRESHOLD = 2500;

  const state = {
    menu: [],
    category: "All",
    history: [],
    cart: [],
    flow: null, // "delivery" | "dining" | "takeaway"
    flowStep: null,
    flowData: {},
    orders: [],
    profile: (() => {
      try {
        const saved = JSON.parse(localStorage.getItem("ut_profile") || "null");
        return saved?.customer_id && saved?.name ? saved : null;
      } catch {
        return null;
      }
    })(),
    authenticated: false,
    ownerSignedIn: false,
    ownerPassword: "",
    customers: [],
    ownerOrders: [],
    sending: false,
    ordering: false,
  };

  const $ = (sel) => document.querySelector(sel);
  const menuList = $("#menuList");
  const chipsEl = $("#categoryChips");
  const chatWidget = $("#chatWidget");
  const chatLauncher = $("#chatLauncher");
  const chatClose = $("#chatClose");
  const chatMessages = $("#chatMessages");
  const chatForm = $("#chatForm");
  const chatInput = $("#chatInput");
  const chatSend = $("#chatSend");
  const dashboardPage = $("#dashboardPage");
  const dashboardNotice = $("#dashboardNotice");
  const dashboardWelcome = $("#dashboardWelcome");
  const homePage = $("#top");
  const homeFooter = $("footer");
  const orderCountBadge = $("#orderCountBadge");
  const chatProfile = $("#chatProfile");
  const chatQuick = $("#chatQuick");
  const chatCartBadge = $("#chatCartBadge");
  const ownerPage = $("#ownerPage");
  let botReplyQueue = Promise.resolve();

  function emojiFor(text) {
    for (const [re, icon] of EMOJI) if (re.test(text)) return icon;
    return "🍽️";
  }

  function money(n) {
    return "Rs " + Number(n || 0).toLocaleString("en-US");
  }

  async function requestJSON(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {}),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.detail || `Request failed (${response.status})`);
      error.status = response.status;
      throw error;
    }
    return data;
  }

  function normalizeOrder(order) {
    const typeLabels = {
      delivery: "Delivery",
      dining: "Dine-In Table",
      takeaway: "Takeaway",
    };
    return {
      ...order,
      id: order.order_id,
      type: order.order_type,
      typeLabel: typeLabels[order.order_type] || order.order_type,
    };
  }

  async function loadCustomerOrders() {
    if (!state.profile) return;
    const query = new URLSearchParams({ name: state.profile.name });
    const rows = await requestJSON(
      `/api/v1/customers/${encodeURIComponent(state.profile.customer_id)}/orders?${query}`
    );
    state.orders = rows.map(normalizeOrder);
    saveOrders();
    renderDashboard();
  }

  async function restoreCustomerSession() {
    if (!state.profile) return;
    let profile;
    try {
      profile = await requestJSON("/api/v1/customers/login", {
        method: "POST",
        body: JSON.stringify(state.profile),
      });
    } catch (error) {
      console.error("Unable to restore customer session:", error);
      if (error.status === 401) {
        state.profile = null;
        localStorage.removeItem("ut_profile");
      }
      updateAuthControls();
      updateOrderBadge();
      return;
    }

    if (state.ownerSignedIn) return;
    state.profile = profile;
    state.authenticated = true;
    localStorage.setItem("ut_profile", JSON.stringify(state.profile));
    updateAuthControls();
    try {
      await loadCustomerOrders();
    } catch (error) {
      console.error("Unable to load customer orders:", error);
    }
    updateOrderBadge();
  }

  function cartSubtotal() {
    return state.cart.reduce((sum, item) => sum + item.price * item.qty, 0);
  }

  function saveOrders() {
    updateOrderBadge();
  }

  function updateOrderBadge() {
    if (state.orders.length > 0) {
      orderCountBadge.textContent = state.orders.length;
      orderCountBadge.hidden = false;
    } else {
      orderCountBadge.hidden = true;
    }
  }

  function updateCartBadge() {
    const count = state.cart.reduce((s, i) => s + i.qty, 0);
    if (count > 0) {
      chatCartBadge.textContent = count;
      chatCartBadge.hidden = false;
    } else {
      chatCartBadge.hidden = true;
    }
  }

  function showProfileForm(show) {
    chatProfile.hidden = !show;
    chatMessages.hidden = show;
    chatQuick.hidden = show;
    chatForm.hidden = show;
    $("#profileError").hidden = true;
    if (show && state.profile) {
      $("#profId").value = state.profile.customer_id || "";
      $("#profName").value = state.profile.name || "";
      $("#profMobile").value = state.profile.mobile_number || "";
      $("#profAddress").value = state.profile.address || "";
    }
  }

  function updateAuthControls() {
    const customerLabel = state.authenticated ? "Sign out" : "Customer sign in";
    $("#customerAuthToggle").textContent = customerLabel;
    $("#chatEditProfile").textContent = customerLabel;
    $("#chatEditProfile").title = customerLabel;
    $("#ownerAuthToggle").textContent = state.ownerSignedIn ? "Owner sign out" : "Owner login";
    $("#dashboardButtonLabel").textContent = state.ownerSignedIn ? "Manage Customers" : "Customer Orders";
    document.querySelectorAll("[data-order-prompt]").forEach((button) => {
      button.hidden = !state.authenticated;
    });
    if (state.menu.length) renderMenu();
  }

  function promptSignIn(message = "Please sign in or create an account to order.") {
    openChat();
    showProfileForm(true);
    const profileError = $("#profileError");
    profileError.textContent = message;
    profileError.hidden = false;
  }

  function signOut(message = "You are signed out. You can still browse the menu, prices, branches, and ask restaurant questions.") {
    state.authenticated = false;
    state.profile = null;
    state.orders = [];
    state.cart = [];
    state.history = [];
    state.flow = null;
    state.flowStep = null;
    state.flowData = {};
    localStorage.removeItem("ut_profile");
    $("#profId").value = "";
    $("#profName").value = "";
    $("#profMobile").value = "";
    $("#profAddress").value = "";
    updateOrderBadge();
    updateCartBadge();
    updateAuthControls();
    if (!dashboardPage.hidden) returnHome();
    chatMessages.innerHTML = "";
    showProfileForm(false);
    botReply(message);
  }

  function toggleCustomerAuth() {
    if (state.authenticated) {
      signOut();
      return;
    }
    if (state.ownerSignedIn) signOutOwner();
    openChat();
    showProfileForm(true);
  }

  function signOutOwner() {
    state.ownerSignedIn = false;
    state.ownerPassword = "";
    state.customers = [];
    state.ownerOrders = [];
    $("#ownerCustomerTableBody").replaceChildren();
    if (!ownerPage.hidden) returnHome();
    updateAuthControls();
  }

  async function toggleOwnerAuth() {
    if (state.ownerSignedIn) {
      signOutOwner();
      return;
    }
    $("#ownerPasswordInput").value = "";
    $("#ownerLoginError").hidden = true;
    $("#ownerLoginPanel").hidden = false;
    $("#ownerPasswordInput").focus();
  }

  function isGuestOrderRequest(message) {
    return /\b(?:i\s+(?:want|would like|need)\s+to\s+(?:order|place an order|get delivery|get takeaway|book|reserve)|place\s+(?:an?\s+)?order|checkout|book\s+(?:a\s+)?table|reserve\s+(?:a\s+)?table|dine[\s-]?in\s+(?:please|now|for)|(?:delivery|takeaway)\s+order|track\s+(?:my\s+)?order)\b/i.test(message);
  }

  function openChat(prefill) {
    chatWidget.hidden = false;
    chatLauncher.hidden = true;
    showProfileForm(false);
    if (!chatMessages.children.length) {
      if (state.authenticated) {
        botReply(
          `Hello, ${state.profile.name}! Welcome to Ember & Spice. I can help you browse the menu, place a delivery or takeaway order, book a dine-in table, or track your orders.`,
          {
            pills: [
              { label: "Show Menu", action: () => showCategories() },
              { label: "Delivery", action: () => startFlow("delivery") },
              { label: "Book a Table", action: () => startFlow("dining") },
              { label: "Takeaway", action: () => startFlow("takeaway") },
            ],
          }
        );
      } else {
        botReply(
          "Welcome to Ember & Spice! Browse the menu and prices, ask about our branches or restaurant, and sign in whenever you are ready to order.",
          {
            pills: [
              { label: "Show Menu", action: () => showCategories() },
              { label: "Branches & Hours", action: () => handleUserInput("Where are your branches and what are your hours?") },
              { label: "Sign in / Create account", action: () => showProfileForm(true) },
            ],
          }
        );
      }
    }
    if (prefill) handleUserInput(prefill);
    else chatInput.focus();
  }

  function closeChat() {
    chatWidget.hidden = true;
    chatLauncher.hidden = false;
  }

  function showTyping() {
    if ($("#typingIndicator")) return;
    const row = document.createElement("div");
    row.className = "msg assistant";
    row.id = "typingIndicator";
    const img = document.createElement("img");
    img.src = "chatbot-logo.svg";
    img.alt = "";
    img.className = "msg-avatar";
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.innerHTML = '<span class="typing-dots"><i></i><i></i><i></i></span>';
    row.append(img, bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function hideTyping() {
    const el = $("#typingIndicator");
    if (el) el.remove();
  }

  function addUserBubble(text) {
    const row = document.createElement("div");
    row.className = "msg user";
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.textContent = text;
    row.appendChild(bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function botReply(text, opts = {}) {
    const showThinking = opts.thinkingAlreadyVisible !== true;
    const renderOptions = { ...opts };
    delete renderOptions.thinkingAlreadyVisible;
    botReplyQueue = botReplyQueue.then(async () => {
      if (showThinking) {
        showTyping();
        await new Promise((resolve) => window.setTimeout(resolve, 320));
      }
      hideTyping();
      renderBotReply(text, renderOptions);
    });
    return botReplyQueue;
  }

  function renderBotReply(text, opts = {}) {
    const row = document.createElement("div");
    row.className = "msg assistant";
    const img = document.createElement("img");
    img.src = "chatbot-logo.svg";
    img.alt = "";
    img.className = "msg-avatar";

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.textContent = text;

    if (opts.dishes && opts.dishes.length) {
      const list = document.createElement("div");
      list.className = "chat-dish-list";
      for (const d of opts.dishes) {
        const card = document.createElement("div");
        card.className = "chat-dish";
        card.innerHTML = `<span class="dish-cat">${d.category || "Dish"}</span><strong>${d.name}</strong><span class="dish-price">${money(d.price_pkr ?? d.price)}</span>`;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.textContent = "+ Add";
        btn.addEventListener("click", () => addToCart(d));
        card.appendChild(btn);
        list.appendChild(card);
      }
      bubble.appendChild(list);
    }

    if (opts.orderCard) {
      const o = opts.orderCard;
      const card = document.createElement("div");
      card.className = "order-card";
      card.innerHTML = `
        <div class="order-card-head"><span>${o.id}</span><span>${o.status}</span></div>
        <div class="order-card-row"><span>Type</span><strong>${o.typeLabel}</strong></div>
        ${o.total ? `<div class="order-card-row"><span>Total</span><strong>${money(o.total)}</strong></div>` : ""}
        <div class="order-card-row"><span>Est. Time</span><strong>${o.eta}</strong></div>
        <div class="order-card-row"><span>Payment</span><strong>${o.payment || "At Restaurant"}</strong></div>
      `;
      const trackBtn = document.createElement("button");
      trackBtn.type = "button";
      trackBtn.className = "order-card-track";
      trackBtn.textContent = "Track Order";
      trackBtn.addEventListener("click", () => {
        addUserBubble("Where is my order?");
        trackLatestOrder(o.id);
      });
      card.appendChild(trackBtn);
      bubble.appendChild(card);
    }

    if (opts.pills && opts.pills.length) {
      const pills = document.createElement("div");
      pills.className = "chat-pills";
      for (const p of opts.pills) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "chat-pill";
        b.textContent = p.label;
        b.addEventListener("click", () => {
          addUserBubble(p.label);
          p.action();
        });
        pills.appendChild(b);
      }
      bubble.appendChild(pills);
    }

    row.append(img, bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function showCategories() {
    const cats = [...new Set(state.menu.map((d) => d.category || "Other"))];
    if (!cats.length) {
      botReply("Menu is still loading. Please try again in a moment.");
      return;
    }
    botReply("Here are our menu categories. Which one would you like to explore?", {
      pills: cats.map((c) => ({ label: c, action: () => showCategoryDishes(c) })),
    });
  }

  function showCategoryDishes(cat) {
    const dishes = state.menu.filter((d) => (d.category || "Other") === cat).slice(0, 6);
    botReply(`Here are our ${cat} dishes. Tap "+ Add" to add any item to your order:`, {
      dishes,
      pills: [
        { label: "All Categories", action: () => showCategories() },
        ...(state.cart.length ? [{ label: "Checkout / Order Now", action: () => startCheckout() }] : []),
      ],
    });
  }

  function addToCart(d) {
    if (!state.authenticated) {
      promptSignIn("Sign in or create an account to add items to your order.");
      return;
    }
    const price = Number(d.price_pkr ?? d.price ?? 0);
    const existing = state.cart.find((i) => i.name === d.name);
    if (existing) existing.qty += 1;
    else state.cart.push({ name: d.name, price, qty: 1 });
    updateCartBadge();

    addUserBubble(`Add 1x ${d.name}`);
    botReply(
      `Added 1x ${d.name} (${money(price)}) to your order.\nCurrent Subtotal: ${money(cartSubtotal())}.\n\nWould you like to add anything else or proceed to order?`,
      {
        pills: [
          { label: "Checkout / Place Order", action: () => startCheckout() },
          { label: "Add More Items", action: () => showCategories() },
        ],
      }
    );
  }

  function startCheckout() {
    if (!state.authenticated) {
      promptSignIn();
      return;
    }
    if (!state.cart.length) {
      botReply("Your cart is empty. Let's pick some dishes first!", {
        pills: [{ label: "Show Menu", action: () => showCategories() }],
      });
      return;
    }
    botReply("How would you like to receive your order?", {
      pills: [
        { label: "Delivery", action: () => startFlow("delivery") },
        { label: "Takeaway", action: () => startFlow("takeaway") },
        { label: "Dine-In (Book Table)", action: () => startFlow("dining") },
      ],
    });
  }

  function startFlow(flow) {
    if (!state.authenticated) {
      promptSignIn("Sign in or create an account to order or book a table.");
      return;
    }
    state.flow = flow;
    state.flowData = {};
    if (flow === "delivery") {
      if (!state.cart.length) {
        botReply("Please add at least one dish to your cart for delivery.", {
          pills: [{ label: "Show Menu", action: () => showCategories() }],
        });
        state.flow = null;
        return;
      }
      state.flowStep = "area";
      botReply("Please select your delivery area:", {
        pills: Object.keys(DELIVERY_AREAS).map((area) => ({
          label: `${area} (Rs ${DELIVERY_AREAS[area]})`,
          action: () => selectDeliveryArea(area),
        })),
      });
    } else if (flow === "dining") {
      state.flowStep = "branch";
      botReply("Which branch would you like to book a table at?", {
        pills: [
          { label: "PECHS", action: () => selectDiningBranch("PECHS") },
          { label: "Gulshan-e-Iqbal", action: () => selectDiningBranch("Gulshan-e-Iqbal") },
        ],
      });
    } else if (flow === "takeaway") {
      if (!state.cart.length) {
        botReply("Please add at least one dish to your cart for takeaway.", {
          pills: [{ label: "Show Menu", action: () => showCategories() }],
        });
        state.flow = null;
        return;
      }
      state.flowStep = "branch";
      botReply("Which branch will you pick up your takeaway from?", {
        pills: [
          { label: "PECHS", action: () => selectTakeawayBranch("PECHS") },
          { label: "Gulshan-e-Iqbal", action: () => selectTakeawayBranch("Gulshan-e-Iqbal") },
        ],
      });
    }
  }

  function selectDeliveryArea(area) {
    const fee = cartSubtotal() >= FREE_DELIVERY_THRESHOLD ? 0 : DELIVERY_AREAS[area] || 100;
    state.flowData.area = area;
    state.flowData.fee = fee;
    state.flowStep = "address";
    botReply(
      `Delivery fee for ${area} is ${fee === 0 ? "FREE (order >= Rs 2,500)" : money(fee)}.\nPlease enter your full delivery address:`
    );
  }

  function selectDiningBranch(branch) {
    state.flowData.branch = branch;
    state.flowStep = "party";
    botReply(`Got it, ${branch} branch. How many guests will be dining? (e.g., 4)`);
  }

  function isValidReservationDate(value) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (!match) return false;
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    const date = new Date(Date.UTC(year, month - 1, day));
    return (
      date.getUTCFullYear() === year &&
      date.getUTCMonth() === month - 1 &&
      date.getUTCDate() === day &&
      value >= localDateKey(new Date())
    );
  }

  function selectTakeawayBranch(branch) {
    state.flowData.branch = branch;
    state.flowStep = "name";
    botReply(`Pickup from ${branch} branch. Please enter your name:`);
  }

  async function confirmOrder() {
    if (state.ordering) return;
    if (!state.authenticated || !state.profile) {
      botReply("Please sign in before placing an order.");
      return;
    }
    const subtotal = cartSubtotal();
    const fee = state.flowData.fee || 0;
    const total = state.flow === "dining" ? 0 : subtotal + fee;
    const payload = {
      customer_id: state.profile.customer_id,
      customer_name: state.profile.name,
      order_type: state.flow,
      items: [...state.cart],
      subtotal,
      fee,
      total,
      details: { ...state.flowData },
      eta: state.flow === "dining" ? "Held for 15 mins" : state.flow === "takeaway" ? "15-20 mins" : "35-45 mins",
      payment: state.flow === "delivery" ? "Cash on delivery" : "Pay at counter",
    };

    state.ordering = true;
    showTyping();
    try {
      const saved = await requestJSON("/api/v1/orders", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      hideTyping();
      const order = normalizeOrder(saved);
      state.orders.unshift(order);
      saveOrders();
      state.cart = [];
      updateCartBadge();
      state.flow = null;
      state.flowStep = null;
      state.flowData = {};

      await botReply(`Thank you! Your ${order.typeLabel.toLowerCase()} is confirmed.`, {
        orderCard: order,
        thinkingAlreadyVisible: true,
        pills: [
          { label: "Track My Order", action: () => trackLatestOrder(order.id) },
          { label: "Open Customer Orders", action: () => openCustomerOrders() },
          { label: "Show Menu", action: () => showCategories() },
        ],
      });
    } catch (error) {
      hideTyping();
      console.error("Unable to save customer order:", error);
      await botReply(`I couldn't save that order: ${error.message}`, {
        pills: [{ label: "Try Again", action: () => confirmOrder() }],
      });
    } finally {
      state.ordering = false;
    }
  }

  function trackLatestOrder(orderId) {
    if (!state.authenticated) {
      promptSignIn("Sign in to view and track your orders.");
      return;
    }
    const order = orderId
      ? state.orders.find((o) => o.id === orderId)
      : state.orders[0];
    if (!order) {
      botReply("You don't have any active orders yet. Would you like to order?", {
        pills: [{ label: "Show Menu", action: () => showCategories() }],
      });
      return;
    }
    botReply(
      `Order ${order.id} (${order.typeLabel})\n- Status: ${order.status}\n- Estimated Time: ${order.eta}${
        order.total ? `\n- Total: ${money(order.total)}` : ""
      }`,
      {
        pills: [{ label: "View All Customer Orders", action: () => openCustomerOrders() }],
      }
    );
  }

  async function handleUserInput(text) {
    const msg = (text || "").trim();
    if (!msg || state.sending) return;

    addUserBubble(msg);
    chatInput.value = "";
    const lower = msg.toLowerCase();

    if (!state.authenticated && isGuestOrderRequest(msg)) {
      promptSignIn("Ordering and table bookings are available after you sign in.");
      return;
    }

    // Handle active 3-flow steps locally for instant, structured UX
    if (state.flow === "delivery") {
      if (state.flowStep === "address") {
        state.flowData.address = msg;
        state.flowStep = "name";
        botReply("Thanks! What is your name?");
        return;
      }
      if (state.flowStep === "name") {
        state.flowData.name = msg;
        state.flowStep = "phone";
        botReply("And your phone number (e.g., 03001234567)?");
        return;
      }
      if (state.flowStep === "phone") {
        state.flowData.phone = msg;
        state.flowStep = "confirm";
        const sub = cartSubtotal();
        const fee = state.flowData.fee || 0;
        const lines = state.cart.map((i) => `- ${i.qty}x ${i.name}: ${money(i.price * i.qty)}`).join("\n");
        botReply(
          `Order Summary:\n${lines}\nSubtotal: ${money(sub)}\nDelivery Fee (${state.flowData.area}): ${money(fee)}\nTotal: ${money(sub + fee)}\nAddress: ${state.flowData.address}\nName: ${state.flowData.name} (${state.flowData.phone})\nPayment: Cash on delivery\n\nConfirm this order?`,
          {
            pills: [
              { label: "Confirm Order", action: () => confirmOrder() },
              { label: "Cancel", action: () => { state.flow = null; botReply("Order cancelled."); } },
            ],
          }
        );
        return;
      }
    } else if (state.flow === "dining") {
      if (state.flowStep === "party") {
        state.flowData.partySize = msg;
        state.flowStep = "date";
        botReply("What date would you like the table? Please use YYYY-MM-DD (e.g., 2026-12-20).");
        return;
      }
      if (state.flowStep === "date") {
        if (!isValidReservationDate(msg)) {
          botReply("Please enter a valid date in YYYY-MM-DD format that is today or later.");
          return;
        }
        state.flowData.date = msg;
        state.flowStep = "time";
        botReply("What time would you like the table? (e.g., 8:00 PM)");
        return;
      }
      if (state.flowStep === "time") {
        state.flowData.time = msg;
        state.flowStep = "name";
        botReply("Under what name should we reserve the table?");
        return;
      }
      if (state.flowStep === "name") {
        state.flowData.name = msg;
        state.flowStep = "confirm";
        botReply(
          `Table Booking Summary:\n- Branch: ${state.flowData.branch}\n- Guests: ${state.flowData.partySize}\n- Date: ${state.flowData.date}\n- Time: ${state.flowData.time}\n- Name: ${state.flowData.name}\n\nConfirm this table reservation?`,
          {
            pills: [
              { label: "Confirm Table", action: () => confirmOrder() },
              { label: "Cancel", action: () => { state.flow = null; botReply("Reservation cancelled."); } },
            ],
          }
        );
        return;
      }
    } else if (state.flow === "takeaway") {
      if (state.flowStep === "name") {
        state.flowData.name = msg;
        state.flowStep = "phone";
        botReply("Please enter your phone number:");
        return;
      }
      if (state.flowStep === "phone") {
        state.flowData.phone = msg;
        state.flowStep = "confirm";
        const sub = cartSubtotal();
        const lines = state.cart.map((i) => `- ${i.qty}x ${i.name}: ${money(i.price * i.qty)}`).join("\n");
        botReply(
          `Takeaway Summary:\n${lines}\nTotal: ${money(sub)}\nPickup Branch: ${state.flowData.branch}\nName: ${state.flowData.name} (${state.flowData.phone})\n\nConfirm takeaway order?`,
          {
            pills: [
              { label: "Confirm Takeaway", action: () => confirmOrder() },
              { label: "Cancel", action: () => { state.flow = null; botReply("Takeaway cancelled."); } },
            ],
          }
        );
        return;
      }
    }

    if (lower.includes("track") || lower.includes("where is my order")) {
      trackLatestOrder();
      return;
    }
    if (lower === "menu" || lower === "show me the menu" || lower === "show menu") {
      showCategories();
      return;
    }

    // Otherwise call Groq-backed /api/v1/assistant/chat with typing indicator
    state.sending = true;
    chatSend.disabled = true;
    showTyping();

    try {
      const data = await requestJSON("/api/v1/assistant/chat", {
        method: "POST",
        body: JSON.stringify({ message: msg, history: state.history }),
      });
      const reply = data.reply || data.detail || "Sorry, I could not process that.";
      await botReply(reply, { thinkingAlreadyVisible: true });
      state.history.push({ role: "user", content: msg }, { role: "assistant", content: reply });
      if (state.history.length > 16) state.history = state.history.slice(-16);
    } catch (error) {
      hideTyping();
      console.error("Assistant request failed:", error);
      await botReply("I couldn't reach the concierge just now. Please try again.");
    } finally {
      state.sending = false;
      chatSend.disabled = false;
      chatInput.focus();
    }
  }

  function localDateKey(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    return [
      date.getFullYear(),
      String(date.getMonth() + 1).padStart(2, "0"),
      String(date.getDate()).padStart(2, "0"),
    ].join("-");
  }

  function appendOrderCard(container, order) {
    const card = document.createElement("article");
    card.className = "dashboard-order";

    const head = document.createElement("div");
    head.className = "dashboard-order-head";
    const title = document.createElement("strong");
    title.textContent = order.id;
    const type = document.createElement("span");
    type.className = "order-type-tag";
    type.textContent = order.typeLabel;
    head.append(title, type);

    const meta = document.createElement("div");
    meta.className = "dashboard-order-meta";
    const addLine = (label, value) => {
      if (!value) return;
      const line = document.createElement("div");
      line.textContent = `${label}: ${value}`;
      meta.appendChild(line);
    };
    const items = (order.items || []).map((item) => `${item.qty}x ${item.name}`).join(", ");
    addLine("Items", items || `Table for ${order.details?.partySize || "-"} at ${order.details?.time || "-"}`);
    addLine("Reservation date", order.type === "dining" ? order.details?.date : "");
    addLine("Status", order.status);
    addLine("Placed", new Date(order.created_at).toLocaleString());
    addLine("Branch", order.details?.branch);
    addLine("Area", order.details?.area);
    addLine("Address", order.details?.address);
    addLine("Total", Number(order.total) > 0 ? `${money(order.total)} · ${order.payment}` : order.payment);
    addLine("Estimated time", order.eta);
    card.append(head, meta);
    container.appendChild(card);
  }

  function renderPeriod(orders, period) {
    const columns = {
      delivery: $(`#${period}Delivery`),
      dining: $(`#${period}Dining`),
      takeaway: $(`#${period}Takeaway`),
    };
    let count = 0;
    for (const [type, column] of Object.entries(columns)) {
      column.innerHTML = "";
      const group = orders.filter((order) => order.type === type);
      count += group.length;
      if (!group.length) {
        const empty = document.createElement("p");
        empty.className = "dashboard-empty";
        empty.textContent = "No matching orders.";
        column.appendChild(empty);
        continue;
      }
      for (const order of group) appendOrderCard(column, order);
    }
    $(`#${period}OrderCount`).textContent = count;
  }

  function renderDashboard() {
    if (!dashboardPage || dashboardPage.hidden) return;
    const from = $("#orderDateFrom").value;
    const to = $("#orderDateTo").value;
    const type = $("#orderTypeFilter").value;
    const today = localDateKey(new Date());
    if (from && to && from > to) {
      dashboardNotice.textContent = "The start date must be on or before the end date.";
      dashboardNotice.hidden = false;
      renderPeriod([], "current");
      renderPeriod([], "previous");
      return;
    }
    const filtered = state.orders.filter((order) => {
      if (type !== "all" && order.type !== type) return false;
      const date = localDateKey(order.created_at);
      if (!date || (from && date < from) || (to && date > to)) return false;
      return true;
    });
    const current = filtered.filter((order) => localDateKey(order.created_at) >= today);
    const previous = filtered.filter((order) => localDateKey(order.created_at) < today);
    dashboardNotice.textContent = filtered.length
      ? ""
      : state.orders.length
        ? "No orders match these filters."
        : "No orders yet. Start a chat to place your first order or book a table.";
    dashboardNotice.hidden = false;
    renderPeriod(current, "current");
    renderPeriod(previous, "previous");
  }

  function ownerHeaders() {
    if (!state.ownerPassword) return {};
    const bytes = new TextEncoder().encode(`owner:${state.ownerPassword}`);
    const binary = Array.from(bytes, (byte) => String.fromCharCode(byte)).join("");
    return { Authorization: `Basic ${btoa(binary)}` };
  }

  function showOwnerError(error, action) {
    const notice = $("#ownerNotice");
    notice.textContent = `Unable to ${action}: ${error.message}`;
    notice.classList.add("error");
    notice.hidden = false;
    if (error.status === 401) {
      signOutOwner();
    }
  }

  async function deleteManagedCustomer(customer) {
    if (!window.confirm(`Delete ${customer.name} (${customer.customer_id}) and all saved orders? This cannot be undone.`)) return;
    try {
      await requestJSON(
        `/api/v1/customers/${encodeURIComponent(customer.customer_id)}`,
        { method: "DELETE", headers: ownerHeaders() }
      );
      if ($("#ownerOriginalCustomerId").value === customer.customer_id) {
        resetOwnerCustomerForm();
      }
      await loadOwnerCustomers();
      const notice = $("#ownerNotice");
      notice.textContent = "Customer and saved orders deleted.";
      notice.classList.remove("error");
      notice.hidden = false;
    } catch (error) {
      showOwnerError(error, "delete customer");
    }
  }

  function resetOwnerCustomerForm() {
    $("#ownerCustomerForm").reset();
    $("#ownerOriginalCustomerId").value = "";
    $("#ownerFormHeading").textContent = "Add customer";
    $("#ownerSaveCustomer").textContent = "Add customer";
    $("#ownerCancelEdit").hidden = true;
  }

  function startEditingCustomer(customer) {
    $("#ownerOriginalCustomerId").value = customer.customer_id;
    $("#ownerCustomerId").value = customer.customer_id;
    $("#ownerCustomerName").value = customer.name;
    $("#ownerCustomerMobile").value = customer.mobile_number || "";
    $("#ownerCustomerAddress").value = customer.address || "";
    $("#ownerFormHeading").textContent = `Update customer ${customer.customer_id}`;
    $("#ownerSaveCustomer").textContent = "Save changes";
    $("#ownerCancelEdit").hidden = false;
    $("#ownerNotice").hidden = true;
    $("#ownerCustomerId").focus();
    window.scrollTo(0, 0);
  }

  function renderOwnerCustomers() {
    const tableBody = $("#ownerCustomerTableBody");
    tableBody.replaceChildren();
    $("#ownerCustomerCount").textContent = state.customers.length;
    $("#ownerCustomerEmpty").hidden = state.customers.length > 0;
    $(".owner-customer-table-wrap").hidden = state.customers.length === 0;
    if (!state.customers.length) {
      return;
    }

    const ordersByCustomer = new Map();
    for (const order of state.ownerOrders) {
      const orders = ordersByCustomer.get(order.customer_id) || [];
      orders.push(order);
      ordersByCustomer.set(order.customer_id, orders);
    }

    for (const customer of state.customers) {
      const customerOrders = ordersByCustomer.get(customer.customer_id) || [];
      const row = document.createElement("tr");
      for (const value of [
        customer.customer_id,
        customer.name,
        customer.mobile_number || "—",
        customer.address || "—",
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      }

      const ordersCell = document.createElement("td");
      const viewOrders = document.createElement("button");
      viewOrders.type = "button";
      viewOrders.className = "chat-pill";
      viewOrders.textContent = `View orders (${customerOrders.length})`;
      viewOrders.disabled = customerOrders.length === 0;
      viewOrders.setAttribute("aria-expanded", "false");
      ordersCell.appendChild(viewOrders);
      row.appendChild(ordersCell);

      const actionsCell = document.createElement("td");
      const actions = document.createElement("div");
      actions.className = "owner-customer-actions";
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "btn owner-edit";
      edit.textContent = "Update";
      edit.addEventListener("click", () => startEditingCustomer(customer));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn owner-delete";
      remove.textContent = "Delete";
      remove.addEventListener("click", () => deleteManagedCustomer(customer));
      actions.append(edit, remove);
      actionsCell.appendChild(actions);
      row.appendChild(actionsCell);
      tableBody.appendChild(row);

      const ordersRow = document.createElement("tr");
      ordersRow.className = "owner-orders-row";
      ordersRow.hidden = true;
      const ordersDetails = document.createElement("td");
      ordersDetails.colSpan = 6;
      const orderList = document.createElement("div");
      orderList.className = "owner-order-list";
      for (const order of customerOrders) {
        appendOrderCard(orderList, normalizeOrder(order));
      }
      ordersDetails.appendChild(orderList);
      ordersRow.appendChild(ordersDetails);
      tableBody.appendChild(ordersRow);

      viewOrders.addEventListener("click", () => {
        ordersRow.hidden = !ordersRow.hidden;
        viewOrders.setAttribute("aria-expanded", String(!ordersRow.hidden));
      });
    }
  }

  async function loadOwnerCustomers() {
    const notice = $("#ownerNotice");
    notice.textContent = "Loading customers...";
    notice.classList.remove("error");
    notice.hidden = false;
    const [customers, orders] = await Promise.all([
      requestJSON("/api/v1/customers", { headers: ownerHeaders() }),
      requestJSON("/api/v1/customers/orders", { headers: ownerHeaders() }),
    ]);
    state.customers = customers;
    state.ownerOrders = orders;
    renderOwnerCustomers();
    notice.hidden = true;
  }

  async function openOwnerDashboard() {
    if (!state.ownerSignedIn) return;
    homePage.hidden = true;
    homeFooter.hidden = true;
    dashboardPage.hidden = true;
    ownerPage.hidden = false;
    chatWidget.hidden = true;
    chatLauncher.hidden = false;
    window.scrollTo(0, 0);
    try {
      await loadOwnerCustomers();
    } catch (error) {
      console.error("Unable to load customers:", error);
      showOwnerError(error, "load customers");
    }
  }

  async function openDashboard() {
    if (state.ownerSignedIn) {
      await openOwnerDashboard();
      return;
    }
    if (!state.authenticated) {
      promptSignIn("Sign in to view your customer orders.");
      return;
    }
    homePage.hidden = true;
    homeFooter.hidden = true;
    dashboardPage.hidden = false;
    dashboardWelcome.textContent = "View the orders placed with your customer account.";
    dashboardNotice.textContent = "Loading your order history...";
    dashboardNotice.hidden = false;
    chatWidget.hidden = true;
    chatLauncher.hidden = false;
    window.scrollTo(0, 0);
    try {
      await loadCustomerOrders();
    } catch (error) {
      console.error("Unable to load order history:", error);
      dashboardNotice.textContent = `Unable to load your orders: ${error.message}`;
      dashboardNotice.hidden = false;
    }
  }

  async function openCustomerOrders() {
    if (!state.authenticated) {
      promptSignIn("Sign in to view your customer orders.");
      return;
    }
    await openDashboard();
    $("#customerOrdersSection").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function returnHome() {
    dashboardPage.hidden = true;
    ownerPage.hidden = true;
    homePage.hidden = false;
    homeFooter.hidden = false;
    window.scrollTo(0, 0);
  }

  function renderMenu() {
    const items =
      state.category === "All"
        ? state.menu
        : state.menu.filter((d) => (d.category || "Other") === state.category);

    menuList.innerHTML = "";
    if (!items.length) {
      menuList.innerHTML = "<p class='lead'>No dishes found in this category.</p>";
      return;
    }

    for (const d of items) {
      const card = document.createElement("article");
      card.className = "dish";
      const art = document.createElement("div");
      art.className = "art";
      art.setAttribute("aria-hidden", "true");
      art.textContent = emojiFor(`${d.name} ${d.category || ""}`);

      const body = document.createElement("div");
      body.className = "body";
      if (d.category) {
        const cat = document.createElement("span");
        cat.className = "cat";
        cat.textContent = d.category;
        body.appendChild(cat);
      }
      const h3 = document.createElement("h3");
      h3.textContent = d.name;
      body.appendChild(h3);
      if (d.description) {
        const p = document.createElement("p");
        p.textContent = d.description;
        body.appendChild(p);
      }

      const row = document.createElement("div");
      row.className = "row";
      const price = document.createElement("span");
      price.className = "price";
      price.textContent = money(d.price_pkr ?? d.price);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = state.authenticated ? "Order in chat" : "Sign in to order";
      btn.addEventListener("click", () => {
        openChat();
        addToCart(d);
      });

      row.append(price, btn);
      body.appendChild(row);
      card.append(art, body);
      menuList.appendChild(card);
    }
  }

  function renderChips() {
    const cats = ["All", ...new Set(state.menu.map((d) => d.category || "Other"))];
    chipsEl.innerHTML = "";
    for (const cat of cats) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip" + (cat === state.category ? " active" : "");
      btn.textContent = cat;
      btn.addEventListener("click", () => {
        state.category = cat;
        renderChips();
        renderMenu();
      });
      chipsEl.appendChild(btn);
    }
  }

  async function loadMenu() {
    try {
      const res = await fetch("/api/v1/menu/items?limit=500");
      if (!res.ok) throw new Error(`Menu request failed: ${res.status}`);
      const data = await res.json();
      state.menu = Array.isArray(data)
        ? data.map((item) => ({
            ...item,
            name: item.item_name,
            price_pkr: item.base_price_pkr,
          }))
        : [];
      renderChips();
      renderMenu();
    } catch (error) {
      console.error("Unable to load menu:", error);
      menuList.innerHTML = "<p class='lead'>Unable to load menu right now. Ask the concierge in chat!</p>";
    }
  }

  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-open-chat]")) openChat();
  });
  chatLauncher.addEventListener("click", () => openChat());
  chatClose.addEventListener("click", closeChat);
  $("#chatEditProfile").addEventListener("click", () => {
    toggleCustomerAuth();
  });
  $("#customerAuthToggle").addEventListener("click", toggleCustomerAuth);
  $("#chatCartBtn").addEventListener("click", () => {
    if (!state.authenticated) {
      promptSignIn("Sign in to use your order cart.");
      return;
    }
    if (!state.cart.length) {
      botReply("Your cart is empty.", { pills: [{ label: "Show Menu", action: () => showCategories() }] });
      return;
    }
    const lines = state.cart.map((i) => `- ${i.qty}x ${i.name}: ${money(i.price * i.qty)}`).join("\n");
    botReply(`Your Cart:\n${lines}\nSubtotal: ${money(cartSubtotal())}`, {
      pills: [
        { label: "Checkout / Place Order", action: () => startCheckout() },
        { label: "Clear Cart", action: () => { state.cart = []; updateCartBadge(); botReply("Cart cleared."); } },
      ],
    });
  });
  async function authenticateCustomer(createAccount) {
    const profileError = $("#profileError");
    const credentials = {
      customer_id: $("#profId").value.trim(),
      name: $("#profName").value.trim(),
    };
    if (createAccount) {
      credentials.mobile_number = $("#profMobile").value.trim();
      credentials.address = $("#profAddress").value.trim();
      if (!credentials.mobile_number || !credentials.address) {
        profileError.textContent = "Enter a mobile number and address to create your account.";
        profileError.hidden = false;
        return;
      }
    }
    const buttons = [$("#profileSignIn"), $("#profileCreate")];
    buttons.forEach((button) => { button.disabled = true; });
    profileError.hidden = true;
    try {
      const signedInProfile = await requestJSON(
        createAccount ? "/api/v1/customers/register" : "/api/v1/customers/login",
        { method: "POST", body: JSON.stringify(credentials) }
      );
      const profile = {
        customer_id: signedInProfile.customer_id,
        name: signedInProfile.name,
      };
      state.profile = profile;
      state.authenticated = true;
      localStorage.setItem("ut_profile", JSON.stringify(profile));
      updateAuthControls();
      showProfileForm(false);
      openChat();
      try {
        await loadCustomerOrders();
      } catch (error) {
        console.error("Unable to load order history after sign-in:", error);
        dashboardNotice.textContent = `Unable to load order history: ${error.message}`;
      }
    } catch (error) {
      console.error(createAccount ? "Customer registration failed:" : "Customer sign-in failed:", error);
      profileError.textContent = error.message;
      profileError.hidden = false;
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  }
  chatProfile.addEventListener("submit", (event) => {
    event.preventDefault();
    authenticateCustomer(false);
  });
  $("#profileSignIn").addEventListener("click", () => authenticateCustomer(false));
  $("#profileCreate").addEventListener("click", () => authenticateCustomer(true));
  $("#ownerLoginForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const passwordInput = $("#ownerPasswordInput");
    const submit = $("#ownerLoginSubmit");
    const errorNotice = $("#ownerLoginError");
    submit.disabled = true;
    errorNotice.hidden = true;
    try {
      await requestJSON("/api/v1/customers/owner/login", {
        method: "POST",
        body: JSON.stringify({ password: passwordInput.value }),
      });
      state.ownerPassword = passwordInput.value;
      state.ownerSignedIn = true;
      if (state.authenticated) signOut();
      state.profile = null;
      state.orders = [];
      localStorage.removeItem("ut_profile");
      passwordInput.value = "";
      $("#ownerLoginPanel").hidden = true;
      updateOrderBadge();
      updateAuthControls();
      await openOwnerDashboard();
    } catch (error) {
      console.error("Owner sign-in failed:", error);
      errorNotice.textContent = error.message;
      errorNotice.hidden = false;
      passwordInput.select();
    } finally {
      submit.disabled = false;
    }
  });
  $("#ownerLoginCancel").addEventListener("click", () => {
    $("#ownerPasswordInput").value = "";
    $("#ownerLoginPanel").hidden = true;
  });
  $("#ownerCustomerForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.ownerSignedIn) return;

    const notice = $("#ownerNotice");
    const originalId = $("#ownerOriginalCustomerId").value;
    const payload = {
      customer_id: $("#ownerCustomerId").value.trim(),
      name: $("#ownerCustomerName").value.trim(),
      mobile_number: $("#ownerCustomerMobile").value.trim(),
      address: $("#ownerCustomerAddress").value.trim(),
    };
    const submit = $("#ownerSaveCustomer");
    submit.disabled = true;
    notice.hidden = true;
    try {
      const result = await requestJSON(
        originalId
          ? `/api/v1/customers/${encodeURIComponent(originalId)}`
          : "/api/v1/customers",
        {
          method: originalId ? "PUT" : "POST",
          headers: ownerHeaders(),
          body: JSON.stringify(payload),
        }
      );
      resetOwnerCustomerForm();
      await loadOwnerCustomers();
      notice.textContent = originalId
        ? `Customer ${result.customer_id} updated.`
        : `Customer ${result.customer_id} added.`;
      notice.classList.remove("error");
      notice.hidden = false;
    } catch (error) {
      showOwnerError(error, originalId ? "update customer" : "add customer");
    } finally {
      submit.disabled = false;
    }
  });
  $("#ownerCancelEdit").addEventListener("click", resetOwnerCustomerForm);
  $("#ownerAuthToggle").addEventListener("click", toggleOwnerAuth);
  $("#openDashboard").addEventListener("click", openCustomerOrders);
  $("#backHome").addEventListener("click", returnHome);
  $("#ownerBackHome").addEventListener("click", returnHome);
  ["orderTypeFilter", "orderDateFrom", "orderDateTo"].forEach((id) => {
    $(`#${id}`).addEventListener("change", renderDashboard);
  });
  $("#clearOrderFilters").addEventListener("click", () => {
    $("#orderTypeFilter").value = "all";
    $("#orderDateFrom").value = "";
    $("#orderDateTo").value = "";
    renderDashboard();
  });
  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    handleUserInput(chatInput.value);
  });
  $("#chatQuick").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-prompt]");
    const orderBtn = e.target.closest("button[data-order-prompt]");
    if (orderBtn) {
      addUserBubble(orderBtn.textContent);
      startFlow(orderBtn.dataset.orderPrompt);
      return;
    }
    if (!btn) return;
    const p = btn.dataset.prompt;
    if (p.includes("menu")) { addUserBubble("Menu"); showCategories(); }
    else handleUserInput(p);
  });

  updateOrderBadge();
  updateAuthControls();
  showProfileForm(false);
  restoreCustomerSession();
  loadMenu();
})();
