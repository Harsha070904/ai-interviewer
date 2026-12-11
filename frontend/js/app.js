const api = "/api/v1";
const state = {
  sessionId: null,
  mode: null,
  questions: [],
  currentQuestion: null,
  candidateName: "",
  videoAgentUrl: null,
  videoStarting: false,
  demoMode: false,
  demoStage: "name",
  demoName: "",
  demoRole: "",
  demoInterview: false,
  demoResumeFile: null,
};
let authState = { authenticated: false, demo: false, user: null };

function show(id) {
  document.querySelectorAll(".screen").forEach((screen) => screen.classList.remove("active"));
  document.getElementById(id).classList.add("active");
  document.body.classList.toggle("dashboard-mode", id !== "landing");
  if (id === "login" && !authState.authenticated) {
    document.getElementById("candidate-identity").textContent = "Sign in to continue";
  } else if (id === "signup" && !authState.authenticated) {
    document.getElementById("candidate-identity").textContent = "Create your account";
  }
  const stages = { candidate: 1, resume: 2, review: 2, mode: 3, interview: 3, "video-room": 3, processing: 4, results: 4 };
  const activeStage = stages[id];
  document.querySelectorAll("[data-progress-step]").forEach((step) => {
    const stepNumber = Number(step.dataset.progressStep);
    step.classList.toggle("completed", stepNumber < activeStage);
    step.classList.toggle("active", stepNumber === activeStage);
    if (stepNumber === activeStage) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  });
  window.scrollTo(0, 0);
}

async function request(path, options = {}) {
  const response = await fetch(api + path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = data.detail?.message || data.error?.message || "The request could not be completed.";
    throw new Error(message);
  }
  return data;
}

function escapeHtml(value) {
  const element = document.createElement("div");
  element.textContent = String(value);
  return element.innerHTML;
}

function toArray(value) {
  if (Array.isArray(value)) return value;
  if (typeof value === "string" && value.trim()) return [value.trim()];
  return [];
}

function resumeItemText(item, fields) {
  if (typeof item === "string") return item;
  if (!item || typeof item !== "object") return "";
  return fields.map((field) => item[field]).filter(Boolean).join(" - ");
}

function updateAuthState(data) {
  authState = {
    authenticated: Boolean(data.authenticated),
    demo: Boolean(data.demo),
    user: data.user || null,
  };
  document.body.classList.toggle("authenticated-mode", authState.authenticated);
  if (authState.authenticated && authState.user?.full_name) {
    document.getElementById("candidate-identity").textContent = authState.user.full_name;
    const accountAvatar = document.querySelector(".account-avatar");
    if (accountAvatar) accountAvatar.textContent = authState.user.full_name.trim().charAt(0).toUpperCase();
    const nameInput = document.querySelector("#candidate-form [name='candidate_name']");
    if (nameInput && !authState.demo) nameInput.value = authState.user.full_name;
  } else if (!authState.authenticated) {
    document.getElementById("candidate-identity").textContent = "Interview workspace";
    const accountAvatar = document.querySelector(".account-avatar");
    if (accountAvatar) accountAvatar.textContent = "A";
  }
}

function showAuthError(message) {
  const activeScreen = document.querySelector(".screen.active")?.id;
  const errorId = activeScreen === "signup" ? "signup-error" : "login-error";
  const target = document.getElementById(errorId);
  if (target) target.textContent = message;
}

async function openDashboard() {
  try {
    const current = await request("/auth/me");
    updateAuthState(current);
    show(current.authenticated ? "candidate" : "login");
  } catch (error) {
    show("login");
    showAuthError(error.message);
  }
}

async function startDemo() {
  const buttons = document.querySelectorAll("[data-demo]");
  const originalLabels = Array.from(buttons, (button) => button.innerHTML);
  buttons.forEach((button) => {
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.textContent = "Starting demo...";
  });
  try {
    const demo = await request("/auth/demo", { method: "POST" });
    updateAuthState(demo);
    await openDemoExperience();
  } catch (error) {
    show("login");
    showAuthError(error.message);
  } finally {
    buttons.forEach((button, index) => {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      button.innerHTML = originalLabels[index];
    });
  }
}

async function waitForDemoTyping(delay = 1400) {
  const history = document.getElementById("demo-chat-history");
  if (!history) return;
  const typing = document.createElement("div");
  typing.className = "typing-indicator";
  typing.setAttribute("role", "status");
  typing.innerHTML = `
    <span class="typing-avatar" aria-hidden="true">B</span>
    <span><strong>Bhoomi is typing</strong><span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span></span>`;
  history.appendChild(typing);
  history.scrollTop = history.scrollHeight;
  await new Promise((resolve) => window.setTimeout(resolve, delay));
  typing.remove();
}

function appendDemoMessage(sender, text) {
  const history = document.getElementById("demo-chat-history");
  if (!history) return;
  const isBhoomi = sender === "Bhoomi";
  history.insertAdjacentHTML("beforeend",
    `<div class="message ${isBhoomi ? "ai" : "candidate"}"><strong>${isBhoomi ? "Bhoomi" : escapeHtml(sender)}</strong><p>${escapeHtml(text)}</p></div>`);
  history.scrollTop = history.scrollHeight;
}

async function openDemoExperience() {
  state.demoMode = true;
  state.demoStage = "name";
  state.demoName = "";
  state.demoRole = "";
  state.demoResumeFile = null;
  state.demoInterview = false;
  state.sessionId = null;
  state.questions = [];
  state.currentQuestion = null;
  state.mode = null;
  document.getElementById("chat-history").innerHTML = "";
  document.getElementById("demo-chat-history").innerHTML = "";
  document.getElementById("demo-resume-actions").hidden = true;
  document.getElementById("demo-start-actions").hidden = true;
  document.getElementById("demo-resume-review").hidden = true;
  document.getElementById("demo-answer-form").hidden = false;
  document.getElementById("demo-answer-input").maxLength = 80;
  document.getElementById("demo-answer-input").placeholder = "Type your name...";
  show("demo");
  await waitForDemoTyping();
  appendDemoMessage(
    "Bhoomi",
    "Hi there! I'm Bhoomi, your AI Interviewer. I'm excited to help you practise for your next interview. Before we begin, I'd love to know a little about you.\n\nFirst, what should I call you?",
  );
  document.getElementById("demo-answer-input").focus();
}

const iconPaths = {
  check: '<path d="m6 12 4 4 8-9"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  message: '<path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Z"/>',
  "check-circle": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  layers: '<path d="m12 3-9 5 9 5 9-5-9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>',
  "message-question": '<path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Z"/><path d="M9.8 9a2.2 2.2 0 1 1 3.2 2c-.7.4-1 1-1 1.7M12 16h.01"/>',
  route: '<circle cx="6" cy="18" r="2"/><circle cx="18" cy="6" r="2"/><path d="M8 18h3a3 3 0 0 0 0-6h-2a3 3 0 0 1 0-6h7"/>',
  "file-text": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Z"/><path d="M14 3v6h6M8 13h8M8 17h6"/>',
  "video-message": '<path d="M4 5h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H9l-5 4v-4H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Z"/><path d="m16 9 5-3v10l-5-3"/>',
  messages: '<path d="M21 15a3 3 0 0 1-3 3H8l-5 3V7a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3Z"/><path d="M8 11h8M8 15h5"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  brain: '<path d="M9.5 4.5A3 3 0 0 0 6 7v.5A3.5 3.5 0 0 0 5.5 14A3 3 0 0 0 9 17.5V20M14.5 4.5A3 3 0 0 1 18 7v.5a3.5 3.5 0 0 1 .5 6.5A3 3 0 0 1 15 17.5V20M9.5 4.5A3.5 3.5 0 0 1 12 8v12M14.5 4.5A3.5 3.5 0 0 0 12 8M6.5 9.5A3 3 0 0 1 9 12M17.5 9.5A3 3 0 0 0 15 12"/>',
  conversation: '<path d="M4 4h16v12H9l-5 4v-4H4Z"/><path d="M8 8h8M8 12h5"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
  "list-check": '<path d="M10 6h10M10 12h10M10 18h10M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>',
  gap: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  "folder-plus": '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/><path d="M12 11v6M9 14h6"/>',
  video: '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>'
};

document.querySelectorAll("[data-icon]").forEach((element) => {
  const name = element.dataset.icon;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon-symbol");
  svg.style.cssText = "fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round";
  svg.innerHTML = iconPaths[name] || iconPaths.check;
  element.replaceWith(svg);
});

document.querySelectorAll("[data-dashboard]").forEach((button) => {
  button.addEventListener("click", openDashboard);
});
document.querySelectorAll("[data-demo]").forEach((button) => {
  button.addEventListener("click", startDemo);
});
const navToggle = document.querySelector(".nav-toggle");
const mainNav = document.getElementById("main-nav");
document.querySelectorAll("[data-auth-route]").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".auth-error").forEach((error) => { error.textContent = ""; });
    show(button.dataset.authRoute);
    mainNav.classList.remove("open");
    navToggle.setAttribute("aria-expanded", "false");
  });
});

navToggle.addEventListener("click", () => {
  const open = mainNav.classList.toggle("open");
  navToggle.setAttribute("aria-expanded", String(open));
});
mainNav.querySelectorAll("a").forEach((link) => link.addEventListener("click", () => {
  mainNav.classList.remove("open");
  navToggle.setAttribute("aria-expanded", "false");
}));
document.getElementById("back-to-home").addEventListener("click", () => show("landing"));
document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector("button[type='submit']");
  const error = document.getElementById("login-error");
  error.textContent = "";
  submit.disabled = true;
  try {
    const result = await request("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    updateAuthState(result);
    show("candidate");
  } catch (requestError) {
    error.textContent = requestError.message;
  } finally {
    submit.disabled = false;
  }
});

document.getElementById("signup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector("button[type='submit']");
  const error = document.getElementById("signup-error");
  error.textContent = "";
  const values = Object.fromEntries(new FormData(form));
  if (values.password !== values.password_confirm) {
    error.textContent = "The passwords do not match.";
    return;
  }
  delete values.password_confirm;
  submit.disabled = true;
  try {
    const result = await request("/auth/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    updateAuthState(result);
    show("candidate");
  } catch (requestError) {
    error.textContent = requestError.message;
  } finally {
    submit.disabled = false;
  }
});

document.getElementById("demo-answer-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.getElementById("demo-answer-input");
  const answer = input.value.trim();
  if (!answer) return;
  if (answer.length > 10000) {
    appendDemoMessage("Bhoomi", "Please keep your response under 10,000 characters.");
    return;
  }
  const submit = event.currentTarget.querySelector("button");
  submit.disabled = true;
  appendDemoMessage(state.demoName || "You", answer);
  input.value = "";

  if (state.demoInterview) {
    try {
      const response = await request(`/sessions/${state.sessionId}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answer_text: answer, question_id: state.currentQuestion.id }),
      });
      if (response.follow_up) {
        await waitForDemoTyping();
        appendDemoMessage("Bhoomi", response.follow_up);
      }
      if (response.completed) {
        await completeInterview();
      } else {
        state.currentQuestion = response.next_question;
        if (!response.follow_up) await waitForDemoTyping();
        appendDemoMessage("Bhoomi", response.next_question.question);
      }
    } catch (error) {
      appendDemoMessage("Bhoomi", error.message);
    }
  } else if (state.demoStage === "name") {
    state.demoName = answer;
    state.demoStage = "role";
    await waitForDemoTyping();
    appendDemoMessage("Bhoomi", `Lovely to meet you, ${state.demoName}! Which job role are you preparing for?`);
    input.maxLength = 120;
    input.placeholder = "e.g. Python Developer";
  } else if (state.demoStage === "role") {
    state.demoRole = answer;
    state.candidateName = state.demoName;
    try {
      const session = await request("/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          candidate_name: state.demoName,
          target_role: state.demoRole,
          experience_level: "Fresher",
          interview_focus: "Mixed",
        }),
      });
      state.sessionId = session.id;
      state.demoStage = "resume";
      await waitForDemoTyping();
      appendDemoMessage(
        "Bhoomi",
        `That's a great choice. I'll tailor our practice around the ${state.demoRole} role.\n\nWould you like to upload your resume? It is optional, but it helps me personalise the questions.`,
      );
      document.getElementById("demo-answer-form").hidden = true;
      document.getElementById("demo-resume-actions").hidden = false;
    } catch (error) {
      appendDemoMessage("Bhoomi", error.message);
    }
  }
  submit.disabled = false;
  input.focus();
});

document.getElementById("demo-skip-resume").addEventListener("click", async () => {
  const actions = document.getElementById("demo-resume-actions");
  actions.hidden = true;
  await waitForDemoTyping();
  appendDemoMessage(
    "Bhoomi",
    "No problem! We can continue without a resume. I'll use your selected job role to prepare our practice session.",
  );
  await prepareDemoInterview(false);
});

document.getElementById("demo-resume-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    appendDemoMessage("Bhoomi", "Please choose a PDF resume file.");
    event.target.value = "";
    return;
  }
  document.getElementById("demo-resume-actions").hidden = true;
  document.getElementById("demo-resume-review").hidden = false;
  document.getElementById("demo-resume-filename").textContent = `Selected: ${file.name}`;
  state.demoResumeFile = file;
});

document.getElementById("demo-analyze-resume").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const file = state.demoResumeFile;
  if (!file) return;
  button.disabled = true;
  document.getElementById("demo-resume-review").hidden = true;
  await waitForDemoTyping();
  appendDemoMessage("Bhoomi", `Thanks! I'm reviewing ${file.name} now.`);
  try {
    const formData = new FormData();
    formData.append("file", file);
    await request(`/sessions/${state.sessionId}/resume`, { method: "POST", body: formData });
    await prepareDemoInterview(true);
  } catch (error) {
    appendDemoMessage("Bhoomi", error.message);
    document.getElementById("demo-resume-actions").hidden = false;
  } finally {
    button.disabled = false;
  }
});

async function prepareDemoInterview(resumeUploaded) {
  try {
    const prepared = await request(`/sessions/${state.sessionId}/prepare`, { method: "POST" });
    state.questions = prepared.questions;
    await waitForDemoTyping();
    const analysis = prepared.analysis || {};
    const skills = toArray(analysis.skills).map((item) => resumeItemText(item, ["name", "skill"])).filter(Boolean).slice(0, 4);
    const summary = resumeUploaded && skills.length
      ? ` I've noted your experience and skills, including ${skills.join(", ")}.`
      : resumeUploaded
        ? " I've reviewed your resume and now have a better understanding of your background."
        : "";
    appendDemoMessage(
      "Bhoomi",
      resumeUploaded
        ? `Thanks! I've reviewed your resume.${summary} We can put that knowledge into practice.`
        : "Perfect! We're ready to begin. I'll ask a few questions related to your target role. Take your time and answer naturally.",
    );
    document.getElementById("demo-start-actions").hidden = false;
  } catch (error) {
    appendDemoMessage("Bhoomi", error.message);
  }
}

document.getElementById("demo-home").addEventListener("click", () => {
  state.demoMode = false;
  show("landing");
});

document.getElementById("demo-start-interview").addEventListener("click", async () => {
  try {
    await request(`/sessions/${state.sessionId}/mode`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "text" }),
    });
    state.mode = "text";
    state.demoInterview = true;
    document.getElementById("demo-start-actions").hidden = true;
    document.getElementById("demo-answer-form").hidden = false;
    document.getElementById("demo-answer-input").placeholder = "Type your answer here...";
    document.getElementById("demo-answer-input").maxLength = 10000;
    document.getElementById("demo-answer-input").focus();
    const first = await request(`/sessions/${state.sessionId}/start`, { method: "POST" });
    state.currentQuestion = first;
    await waitForDemoTyping();
    appendDemoMessage("Bhoomi", first.question);
  } catch (error) {
    alert(error.message);
  }
});

document.getElementById("logout-button").addEventListener("click", async () => {
  const button = document.getElementById("logout-button");
  button.disabled = true;
  try {
    await request("/auth/logout", { method: "POST" });
    updateAuthState({ authenticated: false });
    state.sessionId = null;
    state.mode = null;
    state.questions = [];
    state.currentQuestion = null;
    state.candidateName = "";
    document.getElementById("candidate-form").reset();
    closeVideoFrame();
    show("landing");
  } catch (error) {
    alert(error.message);
  } finally {
    button.disabled = false;
  }
});
document.getElementById("candidate-form").addEventListener("submit", async (event) => {
  event.preventEvent?.();
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form));
  payload.candidate_name = payload.candidate_name.trim();
  payload.target_role = payload.target_role.trim();
  try {
    const session = await request("/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.sessionId = session.id;
    state.candidateName = session.candidate_name;
    document.getElementById("candidate-identity").textContent = state.candidateName || "Interview workspace";
    const accountAvatar = document.querySelector(".account-avatar");
    if (accountAvatar) accountAvatar.textContent = (state.candidateName || "A").trim().charAt(0).toUpperCase();
    show("resume");
  } catch (error) {
    alert(error.message);
  }
});

document.getElementById("resume-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.sessionId) return;
  const file = document.getElementById("resume-file").files[0];
  if (!file) return;
  const status = document.getElementById("resume-status");
  const formElement = event.currentTarget;
  const processingNote = document.getElementById("resume-progress-note");
  formElement.classList.add("is-processing");
  processingNote.hidden = false;
  status.textContent = "Uploading your resume and analysing its contents...";
  const formData = new FormData();
  formData.append("file", file);
  try {
    await request(`/sessions/${state.sessionId}/resume`, { method: "POST", body: formData });
    status.textContent = "Resume processed.";
    const prepared = await request(`/sessions/${state.sessionId}/prepare`, { method: "POST" });
    state.questions = prepared.questions;
    const analysis = prepared.analysis || {};
    const cards = [
      ["Professional summary", escapeHtml(analysis.professional_summary || "")],
      ["Skills", `<div class="tag-row">${toArray(analysis.skills).map((item) => `<span class="tag">${escapeHtml(resumeItemText(item, ["name", "skill"]))}</span>`).join("")}</div>`],
      ["Education", toArray(analysis.education).map((item) => escapeHtml(resumeItemText(item, ["qualification", "institution", "details"]))).filter(Boolean).join("<br>") || "Not found"],
      ["Experience", toArray(analysis.experience).map((item) => escapeHtml(resumeItemText(item, ["title", "organisation"]))).filter(Boolean).join("<br>") || "No professional experience listed"],
      ["Projects", toArray(analysis.projects).map((item) => escapeHtml(resumeItemText(item, ["name", "description"]))).filter(Boolean).join("<br>") || "Not found"],
      ["Unclear details", toArray(analysis.unclear_items).map(escapeHtml).join("<br>") || "None identified"],
    ];
    document.getElementById("analysis-view").innerHTML = cards.map(([title, content]) => `<article class="analysis-card"><h3>${title}</h3><div>${content}</div></article>`).join("");
    show("review");
  } catch (error) {
    status.textContent = error.message;
  } finally {
    formElement.classList.remove("is-processing");
    processingNote.hidden = true;
  }
});

function formatFileSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function showSelectedResume(file) {
  const selectedFile = document.getElementById("selected-file");
  selectedFile.hidden = !file;
  if (!file) return;
  document.getElementById("selected-file-name").textContent = file.name;
  document.getElementById("selected-file-size").textContent = formatFileSize(file.size);
}

const resumeInput = document.getElementById("resume-file");
const uploadZone = document.querySelector(".upload-zone");
resumeInput.addEventListener("change", () => showSelectedResume(resumeInput.files[0]));
document.getElementById("replace-resume").addEventListener("click", () => resumeInput.click());
["dragenter", "dragover"].forEach((eventName) => uploadZone.addEventListener(eventName, (event) => {
  event.preventDefault();
  uploadZone.classList.add("drag-over");
}));
["dragleave", "drop"].forEach((eventName) => uploadZone.addEventListener(eventName, (event) => {
  event.preventDefault();
  uploadZone.classList.remove("drag-over");
}));
uploadZone.addEventListener("drop", (event) => {
  const files = event.dataTransfer.files;
  if (!files.length) return;
  resumeInput.files = files;
  resumeInput.dispatchEvent(new Event("change", { bubbles: true }));
});

document.getElementById("reupload").addEventListener("click", () => show("resume"));
document.getElementById("choose-mode").addEventListener("click", () => show("mode"));

document.querySelectorAll("[data-mode]").forEach((button) => {
  button.addEventListener("click", async () => {
    state.mode = button.dataset.mode;
    try {
      await request(`/sessions/${state.sessionId}/mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: state.mode }),
      });
      if (state.mode === "video") {
        show("video-room");
        document.getElementById("connection-state").textContent = "Review microphone sharing, then connect.";
      }
      else await startTextInterview();
    } catch (error) {
      document.getElementById("video-status").textContent = error.message;
    }
  });
});

async function startTextInterview() {
  closeVideoFrame();
  show("interview");
  try {
    const first = await request(`/sessions/${state.sessionId}/start`, { method: "POST" });
    state.currentQuestion = first;
    await renderQuestion(first);
  } catch (error) {
    alert(error.message);
  }
}

function waitForTyping(delay = 1400) {
  const history = document.getElementById("chat-history");
  if (!history) return Promise.resolve();
  const typing = document.createElement("div");
  typing.className = "typing-indicator";
  typing.setAttribute("role", "status");
  typing.setAttribute("aria-live", "polite");
  typing.innerHTML = `
    <span class="typing-avatar" aria-hidden="true">B</span>
    <span><strong>Bhoomi is typing</strong><span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span></span>`;
  history.appendChild(typing);
  history.scrollTop = history.scrollHeight;
  return new Promise((resolve) => {
    window.setTimeout(() => {
      typing.remove();
      resolve();
    }, delay);
  });
}

async function renderQuestion(question, showTyping = true) {
  if (showTyping) await waitForTyping();
  const history = document.getElementById("chat-history");
  if (!history) return;
  history.insertAdjacentHTML("beforeend",
    `<div class="message ai"><strong>Bhoomi</strong><p>${escapeHtml(question.question)}</p></div>`);
  history.scrollTop = history.scrollHeight;
  document.getElementById("answer-input").value = "";
  document.getElementById("answer-input").focus();
  renderProgress(question.sequence_number);
}

function renderProgress(current) {
  document.getElementById("question-count").textContent =
    `Question ${current} of ${state.questions.length}`;
  const progressList = document.getElementById("progress-list");
  if (!progressList) return;
  progressList.innerHTML = state.questions.map((question) => {
    const className = question.sequence_number < current ? "done" : question.sequence_number === current ? "current" : "";
    return `<div class="progress-item ${className}"><span class="progress-dot"></span><span>Question ${question.sequence_number}</span></div>`;
  }).join("");
}

document.getElementById("answer-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.getElementById("answer-input");
  const answer = input.value.trim();
  if (!answer) return;
  if (answer.length > 10000) {
    alert("Please keep your response under 10,000 characters.");
    return;
  }
  const submit = event.currentTarget.querySelector("button");
  submit.disabled = true;
  const history = document.getElementById("chat-history");
  if (history) history.insertAdjacentHTML("beforeend",
    `<div class="message candidate"><strong>${escapeHtml(state.candidateName)}</strong><p>${escapeHtml(answer)}</p></div>`);
  input.value = "";
  if (history) history.scrollTop = history.scrollHeight;
  try {
    const response = await request(`/sessions/${state.sessionId}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answer_text: answer, question_id: state.currentQuestion.id }),
    });
    if (response.follow_up) {
      await waitForTyping();
      if (history) history.insertAdjacentHTML("beforeend",
        `<div class="message ai"><strong>Bhoomi</strong><p>${escapeHtml(response.follow_up)}</p></div>`);
      if (history) history.scrollTop = history.scrollHeight;
    }
    if (response.completed) {
      await completeInterview();
    } else {
      state.currentQuestion = response.next_question;
      await renderQuestion(response.next_question, !response.follow_up);
    }
  } catch (error) {
    alert(error.message);
  } finally {
    submit.disabled = false;
  }
});

async function startVideoMode() {
  if (state.videoStarting || state.videoAgentUrl) return;
  if (!document.getElementById("video-mic-consent").checked) {
    alert("Please agree to the microphone and data-sharing notice before starting video mode.");
    return;
  }
  state.videoStarting = true;
  const startButton = document.getElementById("start-video");
  startButton.disabled = true;
  document.getElementById("connection-state").textContent = "Preparing your Beyond Presence interviewer...";
  show("video-room");
  try {
    const video = await request(`/sessions/${state.sessionId}/video-session`, { method: "POST" });
    state.videoAgentUrl = video.iframe_url;
    document.getElementById("video-consent-panel").hidden = true;
    document.getElementById("enable-video-mic").disabled = false;
    document.getElementById("end-video-interview").disabled = false;
    document.getElementById("managed-video-frame").src = state.videoAgentUrl;
    document.getElementById("connection-state").textContent =
      "Start the call in the video panel. If microphone access is blocked, open the call separately using the button below.";
  } catch (error) {
    document.getElementById("connection-state").textContent =
      `${error.message} You can switch to text mode if video cannot connect.`;
  } finally {
    state.videoStarting = false;
    startButton.disabled = Boolean(state.videoAgentUrl);
  }
}

document.getElementById("start-video").addEventListener("click", startVideoMode);

function closeVideoFrame() {
  document.getElementById("managed-video-frame").src = "about:blank";
  state.videoAgentUrl = null;
  document.getElementById("video-consent-panel").hidden = false;
  document.getElementById("enable-video-mic").disabled = true;
  document.getElementById("end-video-interview").disabled = true;
}

document.getElementById("enable-video-mic").addEventListener("click", () => {
  if (!state.videoAgentUrl) return;
  const callWindow = window.open(state.videoAgentUrl, "_blank");
  if (!callWindow) {
    document.getElementById("connection-state").textContent =
      "The browser blocked the new tab. Allow pop-ups for this app, then try again.";
    return;
  }
  callWindow.opener = null;
  document.getElementById("connection-state").textContent =
    "Use the call in the new tab and allow microphone access for bey.chat. Return here after ending the call to save your answers.";
});

document.getElementById("end-video-interview").addEventListener("click", async () => {
  if (!await askConfirmation(
    "Save video interview answers?",
    "End the call using the controls inside the video panel first. The app will then retrieve the transcript and save the answers.",
  )) return;
  const finishButton = document.getElementById("end-video-interview");
  finishButton.disabled = true;
  try {
    const finished = await request(`/sessions/${state.sessionId}/video-finish`, { method: "POST" });
    if (!finished.synced) {
      document.getElementById("connection-state").textContent = finished.message;
      finishButton.disabled = false;
      return;
    }
    closeVideoFrame();
    if (finished.cleanup_warning) alert(finished.cleanup_warning);
    await completeInterview();
  } catch (error) {
    document.getElementById("connection-state").textContent = error.message;
    finishButton.disabled = false;
  }
});

document.getElementById("use-text-fallback").addEventListener("click", async () => {
  if (!await askConfirmation(
    "Switch to text interview?",
    "The current video transcript will not be added unless you end the call and save it first. Beyond Presence may still retain the conversation.",
  )) return;
  try {
    closeVideoFrame();
    state.mode = "text";
    await request(`/sessions/${state.sessionId}/mode`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "text" }),
    });
    await startTextInterview();
  } catch (error) {
    alert(error.message);
  }
});

async function completeInterview() {
  show("processing");
  try {
    closeVideoFrame();
    await request(`/sessions/${state.sessionId}/complete`, { method: "POST" });
    const results = await request(`/sessions/${state.sessionId}/results`);
    renderResults(results);
  } catch (error) {
    alert(error.message);
    show(state.mode === "video" ? "video-room" : "interview");
    if (state.mode === "video") {
      const retryButton = document.getElementById("end-video-interview");
      retryButton.textContent = "Retry evaluation";
      retryButton.disabled = false;
    }
  }
}

function renderResults(results) {
  const names = { role_specific:"Role knowledge", problem_solving:"Problem solving", project_resume:"Project & resume", communication:"Communication", behavioural:"Behavioural" };
  const categoryCards = Object.entries(results.category_scores).map(([key, value]) => {
    const score = value.assessed ? value.score : null;
    return `<div class="category">
      <div class="category-heading"><span>${escapeHtml(names[key] || key.replace(/_/g, " "))}</span><strong>${score === null ? "N/A" : `${score}/100`}</strong></div>
      <div class="category-track" aria-hidden="true"><span style="width:${score === null ? 0 : score}%"></span></div>
      ${value.explanation ? `<p>${escapeHtml(value.explanation)}</p>` : ""}
    </div>`;
  }).join("");
  const questionCards = results.question_feedback.map((item, index) =>
    `<details class="question-feedback" ${index === 0 ? "open" : ""}><summary><span>Question ${index + 1}</span><b>${escapeHtml(item.question)}</b></summary>
      <div class="question-feedback-body">
        <p><strong>What went well</strong>${item.worked.length ? item.worked.map(escapeHtml).join("; ") : "No specific strengths noted."}</p>
        <p><strong>Could be improved</strong>${item.missing.length ? item.missing.map(escapeHtml).join("; ") : "No specific gaps noted."}</p>
        <p><strong>Suggested improvement</strong>${escapeHtml(item.suggestion)}</p>
      </div></details>`).join("");
  document.getElementById("results-content").innerHTML = `
    <section class="score-card">
      <div class="overall-score"><span>Overall practice score</span><div class="score-number">${results.overall_score}<small>/100</small></div><div class="overall-track" aria-hidden="true"><span style="width:${results.overall_score}%"></span></div></div>
      <div><h2 class="breakdown-title">Performance breakdown</h2><div class="category-grid">${categoryCards}</div></div>
    </section>
    <div class="feedback-grid">
      <article class="feedback-card"><h2>Strengths</h2><ul>${results.strengths.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></article>
      <article class="feedback-card"><h2>Areas to improve</h2><ul>${results.improvements.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></article>
    </div>
    <section class="answer-analysis"><h2>Your Answer Analysis</h2><p>Review the feedback from every question in your interview.</p>${questionCards}</section>
    <article class="feedback-card recommendations-card"><h2>Suggested revision topics</h2><p>Use these topics to guide your next round of preparation.</p><ul>${results.recommendations.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></article>
    <p class="privacy-note">${escapeHtml(results.practice_note)}</p>`;
  show("results");
}

async function askConfirmation(title, message) {
  const dialog = document.getElementById("confirm-dialog");
  document.getElementById("dialog-title").textContent = title;
  document.getElementById("dialog-message").textContent = message;
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
  });
}

async function endInterview() {
  if (!await askConfirmation("End interview?", "Your submitted answers can be evaluated, with an early completion clearly noted.")) return;
  await completeInterview();
}

document.getElementById("end-interview").addEventListener("click", endInterview);
document.getElementById("print-report").addEventListener("click", () => window.print());
document.getElementById("privacy-button").addEventListener("click", () => alert(
  "Groq processes your resume, interview questions, and answers. Video mode also sends your microphone audio and conversation to Beyond Presence. Deleting a session removes this app's data and attempts to remove its temporary agent settings, but cannot delete a Beyond Presence conversation transcript."
));

document.getElementById("delete-session").addEventListener("click", async () => {
  if (!await askConfirmation(
    "Delete this session?",
    "This removes the resume, answers, questions, and results from this app. If you used video mode, it also attempts to remove the temporary Beyond Presence agent settings; it cannot delete the provider's conversation transcript.",
  )) return;
  try {
    const result = await request(`/sessions/${state.sessionId}`, { method: "DELETE" });
    if (result.provider_cleanup_warning) alert(result.provider_cleanup_warning);
    window.location.reload();
  } catch (error) {
    alert(error.message);
  }
});

document.getElementById("new-interview").addEventListener("click", () => window.location.reload());
