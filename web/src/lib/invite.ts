// Invite codes (data-model.md): 8 characters without look-alikes, shown as K7QM-4XPA.
// Remembered in this browser (localStorage) until the player picks "Forget this code".
// The code goes to the API in the X-Invite-Code header. The only URL it is ever in is the
// invite link (/play?code=), which that page drops once the code checks out.

const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
const CODE = new RegExp(`^[${ALPHABET}]{8}$`);
const KEY = "itr.invite";
const NICK = "itr.nickname";

export function normalise(text: string | null | undefined): string | null {
  if (!text) return null;
  const code = text.replace(/[\s-]/g, "").toUpperCase();
  return CODE.test(code) ? code : null;
}

export function shown(code: string): string {
  return `${code.slice(0, 4)}-${code.slice(4)}`;
}

type Area = "localStorage" | "sessionStorage";

// Any storage call can throw (private mode, blocked or full storage), so none goes bare.
function read(area: Area, key: string): string | null {
  try {
    return window[area].getItem(key);
  } catch {
    return null;
  }
}

function write(area: Area, key: string, value: string): boolean {
  try {
    window[area].setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

function remove(area: Area, key: string): void {
  try {
    window[area].removeItem(key);
  } catch {
    // blocked storage: there is nothing we can remove
  }
}

export function savedCode(): string | null {
  const kept = normalise(read("localStorage", KEY));
  const tabOnly = normalise(read("sessionStorage", KEY));
  if (!tabOnly) return kept;
  // A tab from before the code moved to localStorage (or a save that had to fall back):
  // move it over once. A code already in localStorage wins.
  if (kept || write("localStorage", KEY, tabOnly)) remove("sessionStorage", KEY);
  return kept ?? tabOnly;
}

export function saveCode(code: string): void {
  if (write("localStorage", KEY, code)) {
    remove("sessionStorage", KEY);
  } else {
    // Can't remember it: keep it for this tab, and don't let an older code win.
    remove("localStorage", KEY);
    write("sessionStorage", KEY, code);
  }
}

export function forgetCode(): void {
  remove("localStorage", KEY);
  remove("sessionStorage", KEY);
}

export function savedNickname(): string {
  return read("sessionStorage", NICK) ?? "";
}

export function saveNickname(name: string): void {
  write("sessionStorage", NICK, name);
}
