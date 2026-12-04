const STORAGE_KEY = "tradex-local-demo-user";
const LOCAL_DEMO = import.meta.env.VITE_DEMO_MODE !== "false";

function makeUser(email) {
  const cleanEmail = email.trim().toLowerCase();
  const role = cleanEmail === "organizer@tradex.test" ? "organizer" : "participant";
  const token = `demo:${cleanEmail}:${role}`;
  return {
    idToken: token,
    email: cleanEmail,
    sub: cleanEmail,
    groups: role === "organizer" ? ["Organizers"] : [],
  };
}

export async function getCurrentSession() {
  if (!LOCAL_DEMO) return null;
  const saved = localStorage.getItem(STORAGE_KEY);
  if (!saved) return null;
  try { return JSON.parse(saved); } catch { return null; }
}

export async function signIn(email, password) {
  if (!email.trim() || !password) throw new Error("Enter an email and password.");
  const user = makeUser(email);
  localStorage.setItem(STORAGE_KEY, JSON.stringify(user));
  return user;
}

export async function signUp(email, password) {
  if (!email.trim() || !password) throw new Error("Enter an email and password.");
  return { userConfirmed: true };
}

export async function confirmSignUp() {
  return;
}

export function signOut() {
  localStorage.removeItem(STORAGE_KEY);
}
