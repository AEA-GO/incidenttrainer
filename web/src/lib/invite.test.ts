import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { forgetCode, normalise, saveCode, savedCode, savedNickname, saveNickname, shown } from "./invite";

describe("invite codes", () => {
  it("accepts any case, with or without the dash", () => {
    expect(normalise("k7qm-4xpa")).toBe("K7QM4XPA");
    expect(normalise(" K7QM 4XPA ")).toBe("K7QM4XPA");
  });
  it("refuses look-alikes and wrong lengths", () => {
    expect(normalise("K7QM-4XP0")).toBeNull();
    expect(normalise("K7QM-4XPAA")).toBeNull();
    expect(normalise("")).toBeNull();
    expect(normalise(null)).toBeNull();
  });
  it("shows codes with a dash", () => {
    expect(shown("K7QM4XPA")).toBe("K7QM-4XPA");
  });
});

const KEY = "itr.invite";
const blocked = () => {
  throw new DOMException("blocked", "SecurityError");
};

describe("remembering the code", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("is remembered in a new tab (fresh module, empty sessionStorage)", async () => {
    saveCode("K7QM4XPA");
    sessionStorage.clear();
    vi.resetModules();
    const fresh = await import("./invite");
    expect(fresh.savedCode).not.toBe(savedCode);
    expect(fresh.savedCode()).toBe("K7QM4XPA");
  });

  it("forgetting clears it everywhere", () => {
    saveCode("K7QM4XPA");
    sessionStorage.setItem(KEY, "K7QM4XPA");
    forgetCode();
    expect(savedCode()).toBeNull();
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("moves a code from sessionStorage once", () => {
    sessionStorage.setItem(KEY, "K7QM4XPA");
    expect(savedCode()).toBe("K7QM4XPA");
    expect(localStorage.getItem(KEY)).toBe("K7QM4XPA");
    expect(sessionStorage.getItem(KEY)).toBeNull();
    forgetCode();
    expect(savedCode()).toBeNull();
  });

  it("a remembered code wins over an old tab's one, which is dropped", () => {
    localStorage.setItem(KEY, "K7QM4XPA");
    sessionStorage.setItem(KEY, "K7Q42MXD");
    expect(savedCode()).toBe("K7QM4XPA");
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("nothing throws when storage is blocked", () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(blocked);
    vi.spyOn(window, "sessionStorage", "get").mockImplementation(blocked);
    expect(() => saveCode("K7QM4XPA")).not.toThrow();
    expect(() => forgetCode()).not.toThrow();
    expect(() => saveNickname("nightowl")).not.toThrow();
    expect(savedCode()).toBeNull();
    expect(savedNickname()).toBe("");
  });

  it("nothing throws when every storage call fails", () => {
    for (const method of ["getItem", "setItem", "removeItem"] as const) {
      vi.spyOn(Storage.prototype, method).mockImplementation(blocked);
    }
    expect(() => saveCode("K7QM4XPA")).not.toThrow();
    expect(() => forgetCode()).not.toThrow();
    expect(savedCode()).toBeNull();
  });

  it("keeps the code for this tab when localStorage can't be written", () => {
    localStorage.setItem(KEY, "K7Q42MXD");
    const setItem = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, key, value) {
      if (this === window.localStorage) blocked();
      setItem.call(this, key, value);
    });
    saveCode("K7QM4XPA");
    expect(savedCode()).toBe("K7QM4XPA");
    expect(sessionStorage.getItem(KEY)).toBe("K7QM4XPA");
  });
});
