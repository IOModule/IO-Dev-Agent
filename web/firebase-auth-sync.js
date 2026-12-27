/**
 * IO Dev Agent — Firebase Google Sign-In Gate, Live Online Presence,
 * Project-Join & Recent-Join ntfy Push Alerts, and Admin-Only Dev/ Approvals.
 */

import { initializeApp } from "https://www.gstatic.com/firebasejs/11.1.0/firebase-app.js";
import {
  getAuth,
  GoogleAuthProvider,
  onAuthStateChanged,
  signInWithPopup,
  signOut,
} from "https://www.gstatic.com/firebasejs/11.1.0/firebase-auth.js";
import {
  addDoc,
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  getFirestore,
  increment,
  limit,
  onSnapshot,
  orderBy,
  query,
  serverTimestamp,
  setDoc,
  updateDoc,
} from "https://www.gstatic.com/firebasejs/11.1.0/firebase-firestore.js";

import { ADMIN_EMAIL, FIREBASE_CONFIG, REQUIRE_GOOGLE_AUTH } from "./firebase-config.js";

const $ = (id) => document.getElementById(id);

export const cloudState = {
  ready: false,
  user: null,
  profile: null,
  isAdmin: false,
  osInfo: "Unknown OS",
  activeProject: "",
  db: null,
  auth: null,
  unsubs: [],
  devSyncUnsub: null,
  devSyncSig: "",
  heartbeatTimer: null,
  latestUsers: [],
  ntfyConfig: null,
};

function isConfigured() {
  return Boolean(FIREBASE_CONFIG && FIREBASE_CONFIG.apiKey && FIREBASE_CONFIG.projectId);
}

function setAuthMessage(msg, isError = false) {
  const el = $("authStatusMsg");
  if (!el) return;
  el.textContent = msg;
  el.style.color = isError ? "#FCA5A5" : "#93C5FD";
}

function unlockWorkspace() {
  $("authOverlay")?.classList.add("hidden");
  cloudState.ready = true;
  window.dispatchEvent(new CustomEvent("io-auth-ready", { detail: cloudState }));
}

function lockWorkspace(showRoleStep = false) {
  $("authOverlay")?.classList.remove("hidden");
  $("authSignInStep")?.classList.toggle("hidden", showRoleStep);
  $("authRoleStep")?.classList.toggle("hidden", !showRoleStep);
}

function isUserOnline(u) {
  if (!u || !u.online) return false;
  const ts = u.lastSeenAt || u.lastLoginAt;
  if (!ts) return true;
  const ms = typeof ts.toMillis === "function" ? ts.toMillis() : Date.parse(ts);
  if (!ms || Number.isNaN(ms)) return true;
  // Consider online if heartbeat seen within last 3 minutes
  return Date.now() - ms < 180_000;
}

function isRecentlyJoined(u) {
  if (!u || !u.createdAt) return false;
  const ms = typeof u.createdAt.toMillis === "function" ? u.createdAt.toMillis() : Date.parse(u.createdAt);
  if (!ms || Number.isNaN(ms)) return false;
  return Date.now() - ms < 24 * 60 * 60 * 1000; // last 24 hours
}

function clearAdminListeners() {
  for (const u of cloudState.unsubs) {
    try { u(); } catch {}
  }
  cloudState.unsubs = [];
}

function stopLiveDevSync() {
  if (cloudState.devSyncUnsub) {
    try { cloudState.devSyncUnsub(); } catch {}
    cloudState.devSyncUnsub = null;
  }
  cloudState.devSyncSig = "";
}

function stopPresenceHeartbeat() {
  if (cloudState.heartbeatTimer) {
    clearInterval(cloudState.heartbeatTimer);
    cloudState.heartbeatTimer = null;
  }
}

async function markOffline() {
  stopPresenceHeartbeat();
  if (!cloudState.db || !cloudState.user) return;
  try {
    await updateDoc(doc(cloudState.db, "users", cloudState.user.uid), {
      online: false,
      lastSeenAt: serverTimestamp(),
    });
  } catch {}
}

function startPresenceHeartbeat() {
  stopPresenceHeartbeat();
  const beat = async () => {
    if (!cloudState.db || !cloudState.user) return;
    try {
      await updateDoc(doc(cloudState.db, "users", cloudState.user.uid), {
        online: true,
        lastSeenAt: serverTimestamp(),
        activeProject: (cloudState.activeProject || "").slice(0, 120),
      });
    } catch {}
  };
  cloudState.heartbeatTimer = setInterval(beat, 45_000);
  window.addEventListener("pagehide", () => { markOffline(); }, { once: true });
}

function updateUserBadge() {
  const badge = $("userAccountBadge");
  if (!badge || !cloudState.profile) return;
  const p = cloudState.profile;
  const roleCls = cloudState.isAdmin ? "pill-ok" : p.role === "Trainer" ? "pill-warn" : "pill";
  badge.innerHTML = `
    <span class="user-name" title="${p.email}">${p.name}</span>
    <span class="pill ${roleCls}">${cloudState.isAdmin ? "Admin" : p.role}</span>
    <button id="btnSignOut" class="btn btn-xs" title="Sign out">Sign out</button>
  `;
  badge.classList.remove("hidden");
  $("btnSignOut")?.addEventListener("click", async () => {
    await markOffline();
    clearAdminListeners();
    stopLiveDevSync();
    await signOut(cloudState.auth);
    cloudState.user = null;
    cloudState.profile = null;
    cloudState.isAdmin = false;
    badge.classList.add("hidden");
    $("tabBtnAdmin")?.classList.add("hidden");
    lockWorkspace(false);
  });

  $("tabBtnAdmin")?.classList.toggle("hidden", !cloudState.isAdmin);
  const saveSpecBtn = $("btnSaveSpecJson");
  if (saveSpecBtn) {
    saveSpecBtn.textContent = cloudState.isAdmin
      ? "Save Directly to Official Dev/"
      : "Submit Proposal to Admin for Approval";
  }
}

async function fetchSystemOs() {
  try {
    const r = await fetch("/api/system/info");
    if (r.ok) {
      const j = await r.json();
      cloudState.osInfo = `${j.os} (${j.machine})`;
    }
  } catch {}
}

async function getNtfyConfig() {
  try {
    const cfgSnap = await getDoc(doc(cloudState.db, "app_config", "notifications"));
    if (!cfgSnap.exists()) return null;
    cloudState.ntfyConfig = cfgSnap.data();
    return cloudState.ntfyConfig;
  } catch {
    return null;
  }
}

async function postNtfy(title, message, explicitTopic = null) {
  try {
    const cfg = explicitTopic ? { ntfyEnabled: true, ntfyServer: "https://ntfy.sh", ntfyTopic: explicitTopic } : await getNtfyConfig();
    if (!cfg || !cfg.ntfyEnabled || !cfg.ntfyTopic) return { ok: false, error: "ntfy disabled or topic empty" };
    const res = await fetch("/api/notify/access", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        server: cfg.ntfyServer || "https://ntfy.sh",
        topic: cfg.ntfyTopic,
        title,
        message,
      }),
    });
    const j = await res.json();
    return { ok: Boolean(j.ok), error: j.error || "" };
  } catch (err) {
    console.warn("Notification skipped:", err);
    return { ok: false, error: err.message };
  }
}

async function logUserSessionAndNotify(profile, isFirstJoin) {
  const cfg = await getNtfyConfig();
  const roleLabel = cloudState.isAdmin ? "Admin" : (profile.role || "Student");
  const shouldAlert = Boolean(cfg && cfg.ntfyEnabled && cfg.ntfyTopic && (!cloudState.isAdmin || cfg.alertOnAdmin !== false));

  try {
    await addDoc(collection(cloudState.db, "access_logs"), {
      uid: profile.uid,
      name: profile.name,
      email: profile.email,
      role: roleLabel,
      os: cloudState.osInfo,
      event: isFirstJoin ? "joined" : "opened",
      projectName: (cloudState.activeProject || "").slice(0, 120),
      timestamp: serverTimestamp(),
      clientTime: new Date().toISOString(),
    });
  } catch (err) {
    console.warn("Could not write access log:", err);
  }

  if (shouldAlert) {
    const verb = isFirstJoin ? "NEW JOIN" : "ONLINE NOW";
    await postNtfy(
      `IO DEV [${verb}] — ${profile.name} (${roleLabel})`,
      `Status: ${isFirstJoin ? "Joined IO Dev Agent for the first time" : "Came online"}\nName: ${profile.name}\nEmail: ${profile.email}\nPosition: ${roleLabel}\nSystem: ${cloudState.osInfo}`
    );
  }
}

export async function notifyProjectJoined(projectName) {
  const clean = (projectName || "").trim().slice(0, 120);
  if (!clean || clean === cloudState.activeProject) return;
  cloudState.activeProject = clean;
  if (!cloudState.db || !cloudState.profile || !cloudState.user) return;

  const roleLabel = cloudState.isAdmin ? "Admin" : (cloudState.profile.role || "Student");
  try {
    await updateDoc(doc(cloudState.db, "users", cloudState.user.uid), {
      online: true,
      lastSeenAt: serverTimestamp(),
      activeProject: clean,
    });
    await addDoc(collection(cloudState.db, "access_logs"), {
      uid: cloudState.profile.uid,
      name: cloudState.profile.name,
      email: cloudState.profile.email,
      role: roleLabel,
      os: cloudState.osInfo,
      event: "project",
      projectName: clean,
      timestamp: serverTimestamp(),
      clientTime: new Date().toISOString(),
    });
  } catch (err) {
    console.warn("Could not update project presence:", err);
  }

  const cfg = await getNtfyConfig();
  if (cfg && cfg.ntfyEnabled && cfg.ntfyTopic && cfg.alertOnProject !== false && (!cloudState.isAdmin || cfg.alertOnAdmin !== false)) {
    await postNtfy(
      `IO DEV [PROJECT] — ${cloudState.profile.name} (${roleLabel})`,
      `Project: ${clean}\nName: ${cloudState.profile.name}\nEmail: ${cloudState.profile.email}\nPosition: ${roleLabel}\nSystem: ${cloudState.osInfo}`
    );
  }
}

export async function syncOfficialDevFromCloud() {
  if (!cloudState.db) return 0;
  try {
    const snap = await getDocs(collection(cloudState.db, "dev_library"));
    const specs = [];
    snap.forEach((d) => {
      const data = d.data();
      if (data && data.spec) specs.push(data.spec);
    });
    if (specs.length) {
      await fetch("/api/dev/sync-from-cloud", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ specs }),
      });
      cloudState.devSyncSig = specs
        .map((s) => `${s.id}:${s.updated_at || ""}:${(s.pins || []).length}`)
        .sort()
        .join("|");
      window.dispatchEvent(new CustomEvent("io-dev-synced", { detail: { count: specs.length } }));
    }
    return specs.length;
  } catch (err) {
    console.warn("Cloud Dev/ sync failed:", err);
    return 0;
  }
}

function startLiveDevSync() {
  stopLiveDevSync();
  if (!cloudState.db) return;
  cloudState.devSyncUnsub = onSnapshot(
    collection(cloudState.db, "dev_library"),
    async (snap) => {
      const specs = [];
      snap.forEach((d) => {
        const data = d.data();
        if (data && data.spec) specs.push(data.spec);
      });
      const sig = specs
        .map((s) => `${s.id}:${s.updated_at || ""}:${(s.pins || []).length}`)
        .sort()
        .join("|");
      if (!specs.length || sig === cloudState.devSyncSig) return;
      cloudState.devSyncSig = sig;
      try {
        await fetch("/api/dev/sync-from-cloud", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ specs }),
        });
        window.dispatchEvent(new CustomEvent("io-dev-synced", { detail: { count: specs.length } }));
      } catch (err) {
        console.warn("Live Cloud Dev/ sync failed:", err);
      }
    },
    (err) => console.warn("Live Dev/ listener paused:", err)
  );
}

export async function publishSpecToOfficialDev(spec) {
  if (!cloudState.isAdmin || !cloudState.db) {
    throw new Error("Only the Admin can publish directly to the official Dev/ library.");
  }
  const cleanSpec = { ...spec, verified: true };
  await setDoc(doc(cloudState.db, "dev_library", cleanSpec.id), {
    id: cleanSpec.id,
    name: cleanSpec.name,
    category: cleanSpec.category || "generic",
    spec: cleanSpec,
    approvedBy: cloudState.profile.email,
    updatedAt: serverTimestamp(),
  });
}

export async function deleteOfficialDev(devId) {
  if (!cloudState.isAdmin || !cloudState.db) {
    throw new Error("Only the Admin can delete from the official Dev/ library.");
  }
  await deleteDoc(doc(cloudState.db, "dev_library", devId));
}

export async function submitSpecForApproval(spec) {
  if (!cloudState.db || !cloudState.profile) {
    throw new Error("Sign in with Google first.");
  }
  await addDoc(collection(cloudState.db, "dev_submissions"), {
    devId: spec.id,
    name: spec.name || spec.id,
    category: spec.category || "generic",
    spec,
    status: "pending",
    submittedByUid: cloudState.profile.uid,
    submittedByName: cloudState.profile.name,
    submittedByEmail: cloudState.profile.email,
    submittedByRole: cloudState.profile.role,
    createdAt: serverTimestamp(),
  });
  await postNtfy(
    `IO DEV [APPROVAL NEEDED] — ${spec.name || spec.id}`,
    `${cloudState.profile.name} (${cloudState.profile.email}, ${cloudState.profile.role}) proposed "${spec.name || spec.id}" for official Dev/.`
  );
}

// ---- Admin Oversight Panel (Admin Only) ----
function startAdminOversight() {
  if (!cloudState.isAdmin || !cloudState.db) return;
  clearAdminListeners();

  // 1. Live Online & Joined Roster
  const unsubUsers = onSnapshot(
    query(collection(cloudState.db, "users"), orderBy("lastLoginAt", "desc"), limit(100)),
    (snap) => {
      const wrap = $("adminUsersList");
      if (!wrap) return;
      const users = [];
      snap.forEach((d) => users.push({ id: d.id, ...d.data() }));
      cloudState.latestUsers = users;

      // Sort online users to the top!
      users.sort((a, b) => (isUserOnline(b) ? 1 : 0) - (isUserOnline(a) ? 1 : 0));

      wrap.innerHTML = "";
      let onlineCount = 0;
      for (const u of users) {
        const isMe = u.email && u.email.toLowerCase() === ADMIN_EMAIL.toLowerCase();
        const online = isUserOnline(u);
        const recent = isRecentlyJoined(u);
        if (online) onlineCount++;
        const roleCls = isMe ? "pill-ok" : u.role === "Trainer" ? "pill-warn" : "pill";
        const projPart = u.activeProject ? ` • Project: ${u.activeProject}` : "";
        const row = document.createElement("div");
        row.className = "list-row";
        row.innerHTML = `
          <div class="list-row-main">
            <div class="list-row-title">
              <span style="color:${online ? "#22C55E" : "#64748B"}">●</span>
              ${u.name || "Unknown"}
              <span class="pill ${roleCls}">${isMe ? "Admin" : (u.role || "?")}</span>
              ${online ? '<span class="pill pill-ok">ONLINE</span>' : ""}
              ${recent ? '<span class="pill pill-warn">NEW</span>' : ""}
              ${u.blocked ? '<span class="pill pill-err">BLOCKED</span>' : ""}
            </div>
            <div class="list-row-sub">${u.email || ""} • ${u.runCount || 1} runs${projPart}</div>
          </div>
          ${isMe ? "" : `<button class="btn btn-xs ${u.blocked ? "btn-primary" : "btn-danger"}" data-uid="${u.id}">${u.blocked ? "Unblock" : "Block"}</button>`}
        `;
        row.querySelector("button")?.addEventListener("click", async () => {
          await updateDoc(doc(cloudState.db, "users", u.id), { blocked: !u.blocked });
        });
        wrap.appendChild(row);
      }
      if ($("adminUsersCount")) $("adminUsersCount").textContent = `${users.length} total`;
      if ($("adminOnlineCount")) $("adminOnlineCount").textContent = `${onlineCount} online`;
    }
  );
  cloudState.unsubs.push(unsubUsers);

  // 2. Live Access & Project-Join Feed
  const unsubLogs = onSnapshot(
    query(collection(cloudState.db, "access_logs"), orderBy("timestamp", "desc"), limit(50)),
    (snap) => {
      const wrap = $("adminLogsList");
      if (!wrap) return;
      wrap.innerHTML = "";
      snap.forEach((d) => {
        const l = d.data();
        const when = l.clientTime ? new Date(l.clientTime).toLocaleString() : "just now";
        const action =
          l.event === "joined"
            ? "Joined (New)"
            : l.event === "project"
            ? `Joined Project: ${l.projectName || "?"}`
            : "Came Online";
        const row = document.createElement("div");
        row.className = "list-row";
        row.innerHTML = `
          <div class="list-row-main">
            <div class="list-row-title">${l.name} (${l.role}) — ${action}</div>
            <div class="list-row-sub">${l.email} • ${l.os || ""} • ${when}</div>
          </div>
        `;
        wrap.appendChild(row);
      });
    }
  );
  cloudState.unsubs.push(unsubLogs);

  // 3. Pending Dev/ Submissions Queue
  const unsubSubs = onSnapshot(
    query(collection(cloudState.db, "dev_submissions"), orderBy("createdAt", "desc"), limit(40)),
    (snap) => {
      const wrap = $("adminSubmissionsList");
      if (!wrap) return;
      wrap.innerHTML = "";
      let pendingCount = 0;
      snap.forEach((d) => {
        const s = d.data();
        if (s.status !== "pending") return;
        pendingCount++;
        const row = document.createElement("div");
        row.className = "list-row";
        row.innerHTML = `
          <div class="list-row-main">
            <div class="list-row-title">${s.name} <span class="badge-cat">${s.category}</span></div>
            <div class="list-row-sub">By ${s.submittedByName} (${s.submittedByRole} • ${s.submittedByEmail})</div>
          </div>
          <div class="row gap-xs">
            <button class="btn btn-xs btn-primary" data-act="approve">Approve</button>
            <button class="btn btn-xs btn-danger" data-act="reject">Reject</button>
          </div>
        `;
        row.querySelector('[data-act="approve"]').addEventListener("click", async () => {
          const savedRes = await fetch("/api/dev/save", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ spec: { ...s.spec, verified: true } }),
          });
          const savedJson = await savedRes.json();
          await publishSpecToOfficialDev(savedJson.spec);
          await updateDoc(doc(cloudState.db, "dev_submissions", d.id), {
            status: "approved",
            reviewedBy: cloudState.profile.email,
            reviewedAt: serverTimestamp(),
          });
          window.dispatchEvent(new CustomEvent("io-dev-synced", { detail: { count: 1 } }));
        });
        row.querySelector('[data-act="reject"]').addEventListener("click", async () => {
          await updateDoc(doc(cloudState.db, "dev_submissions", d.id), {
            status: "rejected",
            reviewedBy: cloudState.profile.email,
            reviewedAt: serverTimestamp(),
          });
        });
        wrap.appendChild(row);
      });
      if (!pendingCount) {
        wrap.innerHTML = '<div class="hint">No pending Dev/ component submissions.</div>';
      }
      const badge = $("adminPendingBadge");
      if (badge) {
        badge.textContent = String(pendingCount);
        badge.className = pendingCount > 0 ? "pill pill-warn" : "pill pill-ok";
      }
    }
  );
  cloudState.unsubs.push(unsubSubs);

  // 4. Load Admin ntfy Config
  getDoc(doc(cloudState.db, "app_config", "notifications")).then((snap) => {
    if (snap.exists()) {
      const d = snap.data();
      if ($("adminNtfyEnabled")) $("adminNtfyEnabled").checked = !!d.ntfyEnabled;
      if ($("adminNtfyOnAdmin")) $("adminNtfyOnAdmin").checked = d.alertOnAdmin !== false;
      if ($("adminNtfyOnProject")) $("adminNtfyOnProject").checked = d.alertOnProject !== false;
      if ($("adminNtfyTopic")) $("adminNtfyTopic").value = d.ntfyTopic || "";
    }
  });
}

function bindAdminActions() {
  $("btnAdminSyncAllUp")?.addEventListener("click", async () => {
    const btn = $("btnAdminSyncAllUp");
    btn.disabled = true;
    btn.textContent = "Publishing…";
    try {
      const r = await fetch("/api/dev/all-specs");
      const { specs } = await r.json();
      const verifiedSpecs = specs.filter((sp) => sp.verified !== false);
      const skippedDrafts = specs.length - verifiedSpecs.length;
      for (const sp of verifiedSpecs) {
        await publishSpecToOfficialDev(sp);
      }
      const skipNote = skippedDrafts > 0 ? ` (skipped ${skippedDrafts} unverified DRAFT part(s))` : "";
      alert(`Published ${verifiedSpecs.length} verified Dev/ components to Cloud!${skipNote}`);
    } catch (err) {
      alert(`Publish error: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "Push All Local Dev/ → Cloud";
    }
  });

  $("btnSaveNtfyCfg")?.addEventListener("click", async () => {
    try {
      await setDoc(doc(cloudState.db, "app_config", "notifications"), {
        ntfyEnabled: !!$("adminNtfyEnabled")?.checked,
        alertOnAdmin: !!$("adminNtfyOnAdmin")?.checked,
        alertOnProject: !!$("adminNtfyOnProject")?.checked,
        ntfyServer: "https://ntfy.sh",
        ntfyTopic: ($("adminNtfyTopic")?.value || "").trim(),
        updatedAt: serverTimestamp(),
      });
      alert("ntfy alert settings saved!");
    } catch (err) {
      alert(`Save failed: ${err.message}`);
    }
  });

  $("btnTestNtfy")?.addEventListener("click", async () => {
    const topic = ($("adminNtfyTopic")?.value || "").trim();
    if (!topic) return alert("Enter your private ntfy.sh topic name first!");
    const res = await postNtfy(
      "IO DEV - Test Alert",
      `Test from ${cloudState.profile?.name || "Admin"} (${cloudState.osInfo}). ntfy alerts are active!`,
      topic
    );
    alert(res.ok ? `Test push sent to ntfy.sh/${topic}!` : `Could not send test push: ${res.error || "check internet & topic"}`);
  });

  $("btnSendOnlineSummary")?.addEventListener("click", async () => {
    const topic = ($("adminNtfyTopic")?.value || "").trim();
    if (!topic) return alert("Enter your private ntfy.sh topic name first!");
    const online = cloudState.latestUsers.filter(isUserOnline);
    const recent = cloudState.latestUsers.filter(isRecentlyJoined);
    const lines = [];
    lines.push(`ONLINE NOW (${online.length}):`);
    if (!online.length) lines.push("  (None)");
    for (const u of online) {
      lines.push(`  • ${u.name} [${u.role}] (${u.email})${u.activeProject ? ` - Project: ${u.activeProject}` : ""}`);
    }
    lines.push("");
    lines.push(`RECENTLY JOINED 24h (${recent.length}):`);
    if (!recent.length) lines.push("  (None)");
    for (const u of recent) {
      lines.push(`  • ${u.name} [${u.role}] (${u.email})`);
    }
    const res = await postNtfy("IO DEV - Online & Recent Roster", lines.join("\n"), topic);
    alert(res.ok ? "Online & Recent Summary sent to ntfy!" : `Failed to send summary: ${res.error || "unknown error"}`);
  });
}

// ---- Boot Auth Gate ----
export async function initFirebaseAuthGate() {
  await fetchSystemOs();
  bindAdminActions();

  if (!REQUIRE_GOOGLE_AUTH || !isConfigured()) {
    if (REQUIRE_GOOGLE_AUTH) {
      lockWorkspace(false);
      setAuthMessage("Firebase config is not set yet. Ask Admin to complete setup.", true);
      return;
    }
    unlockWorkspace();
    return;
  }

  const app = initializeApp(FIREBASE_CONFIG);
  const auth = getAuth(app);
  const db = getFirestore(app);
  cloudState.auth = auth;
  cloudState.db = db;

  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: "select_account" });

  $("btnGoogleSignIn")?.addEventListener("click", async () => {
    setAuthMessage("Opening Google Sign-In…");
    try {
      await signInWithPopup(auth, provider);
    } catch (err) {
      setAuthMessage(`Sign-in failed: ${err.message}`, true);
    }
  });

  $("btnCompleteRole")?.addEventListener("click", async () => {
    const user = cloudState.user;
    if (!user) return;
    const name = ($("regNameInput")?.value || user.displayName || "").trim();
    const role = $("regRoleSelect")?.value || "Student";
    if (!name) return setAuthMessage("Please enter your full name.", true);

    setAuthMessage("Registering your account and syncing Dev/ library…");
    const profile = {
      uid: user.uid,
      name,
      email: user.email || "",
      role,
      os: cloudState.osInfo,
      blocked: false,
      online: true,
      activeProject: "",
      runCount: 1,
      createdAt: serverTimestamp(),
      lastLoginAt: serverTimestamp(),
      lastSeenAt: serverTimestamp(),
    };
    await setDoc(doc(db, "users", user.uid), profile);
    cloudState.profile = profile;
    updateUserBadge();
    startPresenceHeartbeat();
    await logUserSessionAndNotify(profile, true);
    await syncOfficialDevFromCloud();
    startLiveDevSync();
    unlockWorkspace();
  });

  onAuthStateChanged(auth, async (user) => {
    if (!user) {
      stopPresenceHeartbeat();
      stopLiveDevSync();
      lockWorkspace(false);
      setAuthMessage("Internet & Google Account required to access IO Dev Agent.");
      return;
    }
    cloudState.user = user;
    cloudState.isAdmin = Boolean(
      ADMIN_EMAIL && user.email && user.email.toLowerCase() === ADMIN_EMAIL.toLowerCase()
    );

    try {
      const uRef = doc(db, "users", user.uid);
      const uSnap = await getDoc(uRef);

      if (uSnap.exists()) {
        const data = uSnap.data();
        if (data.blocked && !cloudState.isAdmin) {
          lockWorkspace(false);
          setAuthMessage("Your access has been paused by the Admin. Please contact your instructor.", true);
          return;
        }
        await updateDoc(uRef, {
          lastLoginAt: serverTimestamp(),
          lastSeenAt: serverTimestamp(),
          online: true,
          os: cloudState.osInfo,
          runCount: increment(1),
        });
        cloudState.profile = { ...data, uid: user.uid, email: user.email || data.email };
        updateUserBadge();
        startPresenceHeartbeat();
        await logUserSessionAndNotify(cloudState.profile, false);
        await syncOfficialDevFromCloud();
        startLiveDevSync();
        if (cloudState.isAdmin) startAdminOversight();
        unlockWorkspace();
      } else if (cloudState.isAdmin) {
        const adminProfile = {
          uid: user.uid,
          name: user.displayName || "Admin",
          email: user.email || ADMIN_EMAIL,
          role: "Admin",
          os: cloudState.osInfo,
          blocked: false,
          online: true,
          activeProject: "",
          runCount: 1,
          createdAt: serverTimestamp(),
          lastLoginAt: serverTimestamp(),
          lastSeenAt: serverTimestamp(),
        };
        await setDoc(uRef, adminProfile);
        cloudState.profile = adminProfile;
        updateUserBadge();
        startPresenceHeartbeat();
        await logUserSessionAndNotify(adminProfile, true);
        await syncOfficialDevFromCloud();
        startLiveDevSync();
        startAdminOversight();
        unlockWorkspace();
      } else {
        if ($("regNameInput")) $("regNameInput").value = user.displayName || "";
        if ($("regEmailDisplay")) $("regEmailDisplay").textContent = user.email || "";
        lockWorkspace(true);
        setAuthMessage("One-time setup: confirm your name and position (Trainer or Student).");
      }
    } catch (err) {
      lockWorkspace(false);
      setAuthMessage(`Could not connect to Google/Firebase (check internet): ${err.message}`, true);
    }
  });
}

window.IOCloud = {
  state: cloudState,
  init: initFirebaseAuthGate,
  syncDev: syncOfficialDevFromCloud,
  publishOfficialDev: publishSpecToOfficialDev,
  deleteOfficialDev,
  submitForApproval: submitSpecForApproval,
  notifyProjectJoined,
};

initFirebaseAuthGate();
