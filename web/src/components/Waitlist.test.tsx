import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { saveCode } from "../lib/invite";
import { CONSENT_TEXT, Waitlist } from "./Waitlist";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
});

function show() {
  return render(
    <MemoryRouter>
      <Waitlist />
    </MemoryRouter>,
  );
}

function fill(email: string, tick = true) {
  fireEvent.change(screen.getByLabelText("Your email"), { target: { value: email } });
  if (tick) fireEvent.click(screen.getByLabelText(CONSENT_TEXT));
  fireEvent.click(screen.getByRole("button", { name: "Join the waitlist" }));
}

describe("the waitlist form", () => {
  it("sends the email and consent, without the invite code, and says so", async () => {
    saveCode("K7QM4XPA");
    const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetch);
    show();
    fill(" someone@example.com ");
    expect(await screen.findByText(/You're on the list/)).toBeTruthy();
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/waitlist");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Invite-Code"]).toBeUndefined();
    expect(JSON.parse(init.body)).toEqual({ email: "someone@example.com", consent: true, referral_note: "" });
  });

  it("asks for consent and a plausible email before any request", () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    show();
    fill("someone@example.com", false);
    expect(screen.getByRole("alert").textContent).toBe("Tick the box to join the list.");
    fill("nope");
    expect(screen.getByRole("alert").textContent).toBe("Enter a valid email address.");
    expect(fetch).not.toHaveBeenCalled();
  });

  it("shows the API's error and lets the person try again", async () => {
    const body = { error: { code: "internal", message: "Something went wrong on our side." } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 500 })));
    show();
    fill("someone@example.com");
    expect((await screen.findByRole("alert")).textContent).toBe("Something went wrong on our side.");
    expect(screen.getByRole("button", { name: "Join the waitlist" }).hasAttribute("disabled")).toBe(false);
  });

  it("links the privacy page", () => {
    show();
    expect(screen.getByRole("link", { name: /What we store/ }).getAttribute("href")).toBe("/privacy");
  });
});
