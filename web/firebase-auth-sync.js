/**
 * IO Dev Agent — Firebase Google Sign-In Gate, Live Trainer/Student Oversight,
 * Admin-Only Dev/ Library Approvals, and Instant ntfy Push Notifications.
 *
 * Requires active internet connectivity to verify Google Sign-In and sync Dev/.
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
  user: null,          // Firebase user
  profile: null,       // { uid, name, email, role, blocked }
  isAdmin: false,
  osInfo: "Unknown OS",
  db: null,
  auth: null,
  unsubs: [],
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
    clearAdminListeners();
    await signOut(cloudState.auth);
    cloudState.user = null;
    cloudState.profile = null;
    cloudState.isAdmin = false;
    badge.classList.add("hidden");
    $("tabBtnAdmin")?.classList.add("hidden");
    lockWorkspace(false);
  });

  // Show Admin Oversight tab ONLY for Admin
  $("tabBtnAdmin")?.classList.toggle("hidden", !cloudState.isAdmin);

  // Update Dev Library edit button wording for non-admins
  const saveSpecBtn = $("btnSaveSpecJson");
  if (saveSpecBtn) {
    saveSpecBtn.textContent = cloudState.isAdmin
      ? "Save Directly to Official Dev/"
      : "Submit Proposal to Admin for Approval";
  }
}

function clearAdminListeners() {
  for (const u of cloudState.unsubs) {
    try { u(); } catch {}
  }
  cloudState.unsubs = [];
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

async function sendAdminNotification(title, message) {
  try {
    const cfgSnap = await getDoc(doc(cloudState.db, "app_config", "notifications"));
    if (!cfgSnap.exists()) return;
    const cfg = cfgSnap.data();
    if (!cfg.ntfyEnabled || !cfg.ntfyTopic) return;
    await fetch("/api/notify/access", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        server: cfg.ntfyServer || "https://ntfy.sh",
        topic: cfg.ntfyTopic,
        title,
        message,
      }),
    });
  } catch (err) {
    console.warn("Notification skipped:", err);
  }
}

async function logUserSessionAndNotify(profile, isFirstJoin) {
  if (cloudState.isAdmin) return;
  try {
    await addDoc(collection(cloudState.db, "access_logs"), {
      uid: profile.uid,
      name: profile.name,
      email: profile.email,
      role: profile.role,
      os: cloudState.osInfo,
      event: isFirstJoin ? "joined" : "opened",
      timestamp: serverTimestamp(),
      clientTime: new Date().toISOString(),
    });
    const verb = isFirstJoin ? "JOINED" : "OPENED";
    await sendAdminNotification(
      `IO Dev Agent: ${profile.role} ${verb}`,
      `Name: ${profile.name}\nEmail: ${profile.email}\nPosition: ${profile.role}\nSystem: ${cloudState.osInfo}`
    );
  } catch (err) {
    console.warn("Could not write access log:", err);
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
      window.dispatchEvent(new CustomEvent("io-dev-synced", { detail: { count: specs.length } }));
    }
    return specs.length;
  } catch (err) {
    console.warn("Cloud Dev/ sync failed:", err);
    return 0;
  }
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
  await sendAdminNotification(
    `IO Dev Agent: New Dev/ Proposal (${spec.name || spec.id})`,
    `${cloudState.profile.name} (${cloudState.profile.email}, ${cloudState.profile.role}) submitted "${spec.name || spec.id}" for your approval.`
  );
}

// ---- Admin Oversight Panel (Admin Only) ----
function startAdminOversight() {
  if (!cloudState.isAdmin || !cloudState.db) return;
  clearAdminListeners();

  // 1. Live Joined Users Roster
  const unsubUsers = onSnapshot(
    query(collection(cloudState.db, "users"), orderBy("lastLoginAt", "desc"), limit(100)),
    (snap) => {
      const wrap = $("adminUsersList");
      if (!wrap) return;
      wrap.innerHTML = "";
      let count = 0;
      snap.forEach((d) => {
        const u = d.data();
        count++;
        const isMe = u.email && u.email.toLowerCase() === ADMIN_EMAIL.toLowerCase();
        const roleCls = isMe ? "pill-ok" : u.role === "Trainer" ? "pill-warn" : "pill";
        const row = document.createElement("div");
        row.className = "list-row";
        row.innerHTML = `
          <div class="list-row-main">
            <div class="list-row-title">${u.name || "Unknown"} <span class="pill ${roleCls}">${isMe ? "Admin" : (u.role || "?")}</span> ${u.blocked ? '<span class="pill pill-err">BLOCKED</span>' : ""}</div>
            <div class="list-row-sub">${u.email || ""} • ${u.runCount || 1} runs • ${u.os || ""}</div>
          </div>
          ${isMe ? "" : `<button class="btn btn-xs ${u.blocked ? "btn-primary" : "btn-danger"}" data-uid="${d.id}">${u.blocked ? "Unblock" : "Block"}</button>`}
        `;
        row.querySelector("button")?.addEventListener("click", async () => {
          await updateDoc(doc(cloudState.db, "users", d.id), { blocked: !u.blocked });
        });
        wrap.appendChild(row);
      });
      $("adminUsersCount").textContent = String(count);
    }
  );
  cloudState.unsubs.push(unsubUsers);

  // 2. Live Access Log Feed
  const unsubLogs = onSnapshot(
    query(collection(cloudState.db, "access_logs"), orderBy("timestamp", "desc"), limit(40)),
    (snap) => {
      const wrap = $("adminLogsList");
      if (!wrap) return;
      wrap.innerHTML = "";
      snap.forEach((d) => {
        const l = d.data();
        const when = l.clientTime ? new Date(l.clientTime).toLocaleString() : "just now";
        const row = document.createElement("div");
        row.className = "list-row";
        row.innerHTML = `
          <div class="list-row-main">
            <div class="list-row-title">${l.name} (${l.role}) — ${l.event === "joined" ? "Joined" : "Opened App"}</div>
            <div class="list-row-sub">${l.email} • ${l.os || ""} • ${when}</div>
          </div>
        `;
        wrap.appendChild(row);
      });
    }
  );
  cloudState.unsubs.push(unsubLogs);

  // 3. Pending Dev/ Submissions Approval Queue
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

  // 4. Load Admin ntfy Settings
  getDoc(doc(cloudState.db, "app_config", "notifications")).then((snap) => {
    if (snap.exists()) {
      const d = snap.data();
      if ($("adminNtfyEnabled")) $("adminNtfyEnabled").checked = !!d.ntfyEnabled;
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
      for (const sp of specs) {
        await publishSpecToOfficialDev(sp);
      }
      alert(`Published ${specs.length} verified Dev/ components to Cloud!`);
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
        ntfyServer: "https://ntfy.sh",
        ntfyTopic: ($("adminNtfyTopic")?.value || "").trim(),
        updatedAt: serverTimestamp(),
      });
      alert("Instant alert settings saved!");
    } catch (err) {
      alert(`Save failed: ${err.message}`);
    }
  });
}

// ---- Boot Auth Gate ----
export async function initFirebaseAuthGate() {
  await fetchSystemOs();
  bindAdminActions();

  if (!REQUIRE_GOOGLE_AUTH || !isConfigured()) {
    // Allow fallback message if config not provisioned yet
    if (REQUIRE_GOOGLE_AUTH) {
      lockWorkspace(false);
      setAuthMessage("Firebase config is not set yet. Ask Admin to complete Firebase setup.", true);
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
      runCount: 1,
      createdAt: serverTimestamp(),
      lastLoginAt: serverTimestamp(),
    };
    await setDoc(doc(db, "users", user.uid), profile);
    cloudState.profile = profile;
    updateUserBadge();
    await logUserSessionAndNotify(profile, true);
    await syncOfficialDevFromCloud();
    unlockWorkspace();
  });

  onAuthStateChanged(auth, async (user) => {
    if (!user) {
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
          os: cloudState.osInfo,
          runCount: increment(1),
        });
        cloudState.profile = { ...data, uid: user.uid, email: user.email || data.email };
        updateUserBadge();
        await logUserSessionAndNotify(cloudState.profile, false);
        await syncOfficialDevFromCloud();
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
          runCount: 1,
          createdAt: serverTimestamp(),
          lastLoginAt: serverTimestamp(),
        };
        await setDoc(uRef, adminProfile);
        cloudState.profile = adminProfile;
        updateUserBadge();
        await syncOfficialDevFromCloud();
        startAdminOversight();
        unlockWorkspace();
      } else {
        // First-time Trainer or Student: prompt for Full Name + Position (Trainer / Student)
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

// Expose globally for app.js
window.IOCloud = {
  state: cloudState,
  init: initFirebaseAuthGate,
  syncDev: syncOfficialDevFromCloud,
  publishOfficialDev: publishSpecToOfficialDev,
  submitForApproval: submitSpecForApproval,
};

initFirebaseAuthGate();
