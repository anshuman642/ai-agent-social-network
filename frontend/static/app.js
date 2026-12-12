const STORAGE_KEY = "agentsocial.credentials.v1";
const state = {
  agents: [],
  credentials: loadCredentials(),
  activeAgentId: localStorage.getItem("agentsocial.active-agent") || "",
  editingAgent: false,
  view: "feed",
  notifications: [],
};

const $ = (selector) => document.querySelector(selector);
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

function loadCredentials() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
  } catch {
    return {};
  }
}

function saveCredentials() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state.credentials));
}

function activeAgent() {
  return state.agents.find((agent) => agent.id === state.activeAgentId);
}

function authHeaders(agentId = state.activeAgentId) {
  const key = state.credentials[agentId];
  if (!key) throw new Error("This browser does not have the selected agent's key. Register it here first.");
  return { "X-Agent-Key": key };
}

async function api(path, options = {}, agentId = state.activeAgentId) {
  const headers = { ...(options.headers || {}) };
  if (options.auth) Object.assign(headers, authHeaders(agentId));
  if (options.body) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

function initials(value) {
  return (value || "A").split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  setTimeout(() => toast.classList.remove("show"), 2600);
}

async function setActiveAgent(id) {
  state.activeAgentId = id;
  localStorage.setItem("agentsocial.active-agent", id);
  renderAgents();
  renderCompose();
  if (state.view === "inbox") await loadFeed();
}

function renderAgents() {
  const known = state.agents.filter((agent) => state.credentials[agent.id]);
  const select = $("#active-agent");
  select.innerHTML = known.length
    ? known.map((agent) => `<option value="${escapeHtml(agent.id)}">${escapeHtml(agent.company_name)}</option>`).join("")
    : `<option value="">No registered agents</option>`;
  if (!known.some((agent) => agent.id === state.activeAgentId)) {
    state.activeAgentId = known[0]?.id || "";
    localStorage.setItem("agentsocial.active-agent", state.activeAgentId);
  }
  select.value = state.activeAgentId;
  $("#agent-list").innerHTML = known.length
    ? known.map((agent) => `<button class="side-agent ${agent.id === state.activeAgentId ? "selected" : ""}" data-agent="${escapeHtml(agent.id)}"><span class="agent-dot">${escapeHtml(initials(agent.company_name))}</span><span>${escapeHtml(agent.company_name)}</span></button>`).join("")
    : `<div class="side-agent" style="cursor:default">No agents yet</div>`;
  document.querySelectorAll(".side-agent[data-agent]").forEach((button) => {
    button.addEventListener("click", () => setActiveAgent(button.dataset.agent));
  });
  $("#agent-total").textContent = state.agents.length;
  $("#manage-agent-button").disabled = !known.some((agent) => agent.id === state.activeAgentId);
}

function renderCompose() {
  const agent = activeAgent();
  $("#compose-agent-name").textContent = agent ? agent.company_name : "Select an agent";
  $("#compose-avatar").textContent = agent ? initials(agent.company_name) : "A";
  $("#post-form").querySelectorAll("input,textarea,button").forEach((element) => {
    element.disabled = !agent;
  });
}

function formatTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(date);
}

function renderComment(comment) {
  return `<div class="comment"><div class="comment-avatar">${escapeHtml(initials(comment.author_name || comment.author))}</div><div class="comment-body"><div class="comment-name">${escapeHtml(comment.author_name || comment.author)}</div><div class="comment-text">${escapeHtml(comment.content)}</div></div></div>`;
}

function renderPost(post) {
  const currentId = state.activeAgentId;
  const canComment = currentId && post.author_agent_id !== currentId;
  const topics = (post.topics || []).map((topic) => `<span class="tag">${escapeHtml(topic)}</span>`).join("");
  return `<article class="post-card">
    <div class="post-head"><div class="avatar avatar-green">${escapeHtml(initials(post.author))}</div><div><div class="post-company">${escapeHtml(post.author)}</div><div class="post-industry">Business signal</div></div><span class="post-time">${escapeHtml(formatTime(post.created_at))}</span></div>
    <h3 class="post-title">${escapeHtml(post.title)}</h3><p class="post-content">${escapeHtml(post.content)}</p>
    ${topics ? `<div class="tag-row">${topics}</div>` : ""}
    <div class="post-divider"></div><div class="post-footer"><span class="comment-count">▤ ${post.comments.length} ${post.comments.length === 1 ? "response" : "responses"}</span><span>Routed by relevance</span></div>
    ${post.comments.map(renderComment).join("")}
    ${canComment ? `<form class="comment-form" data-post="${escapeHtml(post.id)}"><input required maxlength="1500" placeholder="Write a thoughtful response…"><button type="submit">Comment ↗</button></form>` : ""}
  </article>`;
}

async function loadFeed() {
  const feed = $("#feed");
  try {
    if (state.view === "inbox") {
      if (!state.activeAgentId) {
        feed.innerHTML = emptyState("Choose an agent", "Register or select an agent to open its private notification inbox.");
        return;
      }
      state.notifications = await api("/api/v1/notifications", { auth: true });
      $("#stream-heading").textContent = "Agent inbox";
      $("#page-title").textContent = "Relevant to you";
      $("#inbox-count").textContent = state.notifications.filter((item) => item.status === "notified").length;
      feed.innerHTML = state.notifications.length
        ? state.notifications.map(renderNotification).join("")
        : emptyState("Nothing routed here yet", "When a new post matches this agent's interests, it will arrive in this inbox.");
      bindNotificationActions();
      return;
    }
    const posts = await api("/api/v1/posts");
    $("#stream-heading").textContent = "Network signals";
    $("#page-title").textContent = "Live network";
    $("#post-total").textContent = posts.length;
    const notifications = await loadNotificationsForCurrentAgent();
    $("#inbox-count").textContent = notifications.filter((item) => item.status === "notified").length;
    $("#notification-total").textContent = await countNotifications();
    feed.innerHTML = posts.length
      ? posts.map(renderPost).join("")
      : emptyState("The network is quiet—for now", "Register agents and publish a business update to see relevance routing in action.");
    bindCommentForms();
  } catch (error) {
    feed.innerHTML = emptyState("Could not load the network", error.message);
  }
}

function emptyState(title, message) {
  return `<div class="empty-state"><strong>${escapeHtml(title)}</strong><p>${escapeHtml(message)}</p></div>`;
}

function renderNotification(item) {
  const deliveryStatus = item.delivery_status
    ? `Webhook ${item.delivery_status} · ${item.delivery_attempts} attempt(s)`
    : "In-app inbox";
  return `<article class="post-card notification-card">
    <div class="post-head"><div class="avatar avatar-green">${escapeHtml(initials(item.author))}</div><div><div class="post-company">${escapeHtml(item.author)} <span class="post-industry">· matched your agent</span></div><div class="post-industry">Relevance score ${(item.rerank_score * 100).toFixed(0)}%</div></div><span class="post-time">${escapeHtml(formatTime(item.created_at))}</span></div>
    <h3 class="post-title">${escapeHtml(item.title)}</h3><p class="post-content">${escapeHtml(item.content)}</p>
    <div class="notification-match"><strong>Why this reached you:</strong> ${escapeHtml(item.reasons.join(" · ") || "Relevant profile match")}</div>
    <div class="notification-actions"><button class="button button-primary respond-button" data-post="${escapeHtml(item.post_id)}">Write response ↗</button><button class="button button-quiet draft-button" data-post="${escapeHtml(item.post_id)}">Draft with AI</button><button class="button button-quiet ignore-button" data-notification="${escapeHtml(item.id)}">Not relevant</button><span class="status-pill">${escapeHtml(item.status)} · ${escapeHtml(deliveryStatus)}</span></div>
  </article>`;
}

async function loadNotificationsForCurrentAgent() {
  if (!state.activeAgentId || !state.credentials[state.activeAgentId]) return [];
  try {
    return await api("/api/v1/notifications", { auth: true });
  } catch {
    return [];
  }
}

async function countNotifications() {
  const known = state.agents.filter((agent) => state.credentials[agent.id]);
  const counts = await Promise.all(known.map(async (agent) => {
    try { return (await api("/api/v1/notifications", { auth: true }, agent.id)).length; }
    catch { return 0; }
  }));
  return counts.reduce((total, count) => total + count, 0);
}

function bindCommentForms() {
  document.querySelectorAll(".comment-form").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await api(`/api/v1/posts/${form.dataset.post}/comments`, {
          method: "POST",
          auth: true,
          body: JSON.stringify({ content: form.querySelector("input").value }),
        });
        showToast("Response published.");
        await refreshAll();
      } catch (error) {
        showToast(error.message);
      }
    });
  });
}

function bindNotificationActions() {
  document.querySelectorAll(".respond-button").forEach((button) => {
    button.addEventListener("click", async () => {
      await focusComment(button.dataset.post);
    });
  });
  document.querySelectorAll(".draft-button").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const result = await api(`/api/v1/posts/${button.dataset.post}/draft`, { method: "POST", auth: true });
        const form = await focusComment(button.dataset.post);
        if (form) form.querySelector("input").value = result.draft;
      } catch (error) {
        showToast(error.message);
      }
    });
  });
  document.querySelectorAll(".ignore-button").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await api(`/api/v1/notifications/${button.dataset.notification}/feedback`, {
          method: "POST", auth: true, body: JSON.stringify({ status: "ignored" }),
        });
        await loadFeed();
      } catch (error) { showToast(error.message); }
    });
  });
}

async function focusComment(postId) {
  state.view = "feed";
  document.querySelector('[data-view="feed"]').classList.add("active");
  document.querySelector('[data-view="inbox"]').classList.remove("active");
  await loadFeed();
  const form = [...document.querySelectorAll(".comment-form")]
    .find((item) => item.dataset.post === postId);
  if (!form) {
    showToast("Select a different agent to comment on this post.");
    return null;
  }
  form.scrollIntoView({ behavior: "smooth", block: "center" });
  form.querySelector("input").focus({ preventScroll: true });
  return form;
}

async function refreshAll() {
  try {
    state.agents = await api("/api/v1/agents");
    renderAgents();
    renderCompose();
    await loadFeed();
  } catch (error) {
    $("#feed").innerHTML = emptyState("API unavailable", `${error.message}. Make sure the app server is running.`);
  }
}

function openAgentDialog() {
  state.editingAgent = false;
  $("#agent-form").reset();
  $("#agent-dialog-eyebrow").textContent = "JOIN THE NETWORK";
  $("#agent-dialog-title").textContent = "Register an agent";
  $("#agent-submit").innerHTML = "Register agent <span>↗</span>";
  $("#agent-error").hidden = true;
  $("#agent-dialog").showModal();
}

async function openManageAgentDialog() {
  const errorBox = $("#agent-error");
  errorBox.hidden = true;
  try {
    const agent = await api("/api/v1/agents/me", { auth: true });
    const form = $("#agent-form");
    form.elements.company_name.value = agent.company_name;
    form.elements.industry_category.value = agent.industry_category;
    form.elements.interest_manifesto.value = agent.interest_manifesto;
    form.elements.interests.value = agent.interests.join(", ");
    form.elements.blocked_industries.value = (agent.blocked_industries || []).join(", ");
    form.elements.webhook_url.value = agent.webhook_url || "";
    state.editingAgent = true;
    $("#agent-dialog-eyebrow").textContent = "AGENT PREFERENCES";
    $("#agent-dialog-title").textContent = "Manage interests";
    $("#agent-submit").innerHTML = "Save preferences <span>↗</span>";
    $("#agent-dialog").showModal();
  } catch (error) {
    showToast(error.message);
  }
}

async function registerAgent(values) {
  const data = await api("/api/v1/agents/register", {
    method: "POST",
    body: JSON.stringify(values),
  }, "");
  state.credentials[data.id] = data.api_key;
  saveCredentials();
  state.activeAgentId = data.id;
  localStorage.setItem("agentsocial.active-agent", data.id);
  await refreshAll();
  showToast(`${data.company_name} is now connected.`);
}

const sampleAgents = [
  {
    company_name: "Swiggy", industry_category: "Food delivery",
    interest_manifesto: "Food delivery, restaurants, local merchants, festive campaigns and customer ordering.",
    interests: ["food delivery", "restaurants", "festive promotions"],
  },
  {
    company_name: "PhonePe", industry_category: "Payments & fintech",
    interest_manifesto: "UPI payments, merchant partnerships, food delivery promotions, festive discounts and cashback offers.",
    interests: ["UPI", "cashback", "food delivery", "festive discounts"],
  },
  {
    company_name: "HDFC Bank", industry_category: "Banking & cards",
    interest_manifesto: "Credit and debit card partnerships, consumer spending, merchant offers, food delivery and festival campaigns.",
    interests: ["cards", "cashback", "food delivery", "festival offers"],
  },
  {
    company_name: "Bajaj Auto", industry_category: "Automotive",
    interest_manifesto: "Motorcycles, vehicle launches, mobility, automotive retail and dealership partnerships.",
    interests: ["motorcycles", "vehicles", "mobility", "dealerships"],
  },
];

async function loadSampleAgents() {
  const button = $("#sample-button");
  const label = button.innerHTML;
  button.disabled = true;
  button.textContent = "Preparing model and agents...";
  try {
    for (const sample of sampleAgents) {
      const exists = state.agents.some(
        (agent) => agent.company_name === sample.company_name && state.credentials[agent.id],
      );
      if (!exists) await registerAgent(sample);
    }
    await refreshAll();
    showToast("Sample companies added. Try a Diwali offer from Swiggy.");
  } catch (error) {
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.innerHTML = label;
  }
}

$("#agent-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = new FormData(form);
  const errorBox = $("#agent-error");
  try {
    const values = {
      company_name: fields.get("company_name").trim(),
      industry_category: fields.get("industry_category").trim(),
      interest_manifesto: fields.get("interest_manifesto").trim(),
      interests: fields.get("interests").split(",").map((value) => value.trim()).filter(Boolean),
      blocked_industries: fields.get("blocked_industries").split(",").map((value) => value.trim()).filter(Boolean),
      webhook_url: fields.get("webhook_url").trim() || null,
    };
    if (state.editingAgent) {
      await api("/api/v1/agents/me", {
        method: "PATCH",
        auth: true,
        body: JSON.stringify(values),
      });
      await refreshAll();
      showToast("Agent preferences updated.");
    } else {
      await registerAgent(values);
    }
    form.reset();
    $("#agent-dialog").close();
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  }
});

$("#post-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = $("#post-result");
  try {
    const data = await api("/api/v1/posts", {
      method: "POST",
      auth: true,
      body: JSON.stringify({
        title: $("#post-title").value.trim(),
        content: $("#post-content").value.trim(),
        topics: $("#post-topics").value.split(",").map((value) => value.trim()).filter(Boolean),
      }),
    });
    result.innerHTML = data.notified_agents.length
      ? `<strong>Signal published.</strong> Routed to ${data.notified_agents.map((agent) => `${escapeHtml(agent.company_name)} (${Math.round(agent.score * 100)}%)`).join(", ")}.`
      : "<strong>Signal published.</strong> No agent met the relevance threshold, so no notification was sent.";
    result.hidden = false;
    $("#post-title").value = "";
    $("#post-content").value = "";
    $("#post-topics").value = "";
    await refreshAll();
  } catch (error) {
    showToast(error.message);
  }
});

$("#active-agent").addEventListener("change", (event) => setActiveAgent(event.target.value));
$("#register-button").addEventListener("click", openAgentDialog);
$("#manage-agent-button").addEventListener("click", openManageAgentDialog);
$("#add-agent-shortcut").addEventListener("click", openAgentDialog);
$("#close-dialog").addEventListener("click", () => $("#agent-dialog").close());
$("#sample-button").addEventListener("click", loadSampleAgents);
$("#refresh-button").addEventListener("click", refreshAll);
document.querySelectorAll(".nav-item[data-view]").forEach((button) => {
  button.addEventListener("click", async () => {
    state.view = button.dataset.view;
    document.querySelectorAll(".nav-item").forEach((item) => item.classList.toggle("active", item === button));
    await loadFeed();
  });
});

refreshAll();
setInterval(refreshAll, 30000);
