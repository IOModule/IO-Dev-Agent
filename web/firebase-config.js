// Firebase & Admin configuration for IO Dev Agent (Project: nelhorr-private)
// Note: Firebase Web SDK config values are public client identifiers; all access
// and Admin-only Dev/ permissions are strictly enforced server-side by firestore.rules.
export const FIREBASE_CONFIG = {
  apiKey: "AIzaSyBhQT9spCwBUCFu6ueRx8PpNSFxZdP_KFU",
  authDomain: "nelhorr-private.firebaseapp.com",
  projectId: "nelhorr-private",
  storageBucket: "nelhorr-private.firebasestorage.app",
  messagingSenderId: "408296385968",
  appId: "1:408296385968:web:e0d55197502d49b130ba75",
};

// Only this verified Google Account has Admin privileges (approve/edit official Dev/,
// view Trainer/Student roster & live access logs, block/unblock users).
export const ADMIN_EMAIL = "nasser.el.horr@gmail.com";

export const REQUIRE_GOOGLE_AUTH = true;
