import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

afterEach(cleanup);

function at(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe("the site", () => {
  it("home page has the promise and the invite box", () => {
    at("/");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Your first on-call shift");
    expect(screen.getByLabelText("Have an invite code?")).toBeTruthy();
  });

  it("a malformed code is caught before any request", () => {
    at("/");
    fireEvent.change(screen.getByLabelText("Have an invite code?"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(screen.getByText(/8 letters and digits/)).toBeTruthy();
  });

  it("an invite link without a code says so", () => {
    at("/play");
    expect(screen.getByText("This link has no valid invite code.")).toBeTruthy();
  });

  it("unknown pages get a 404 page", () => {
    at("/no/such/page");
    expect(screen.getByText("Nothing on call here.")).toBeTruthy();
  });
});

describe("forgetting the invite code", () => {
  const lab = {
    id: "example-lab",
    order: 1,
    title: "Example lab",
    hook: "An example.",
    level: "intern",
    minutes: 10,
    skills: [],
    tools: [],
    terminal: false,
  };
  const course = { id: "example", title: "Example course", summary: "", labs: [lab] };
  const invite = { games_total: 6, games_left: 5, games_left_today: 3 };
  let withInvite = true;

  beforeEach(() => {
    withInvite = true;
    localStorage.setItem("itr.invite", "K7QM4XPA");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const body = url === "/api/course" ? { ...course, ...(withInvite && { invite }) } : lab;
        return new Response(JSON.stringify(body));
      }),
    );
  });
  afterEach(() => {
    localStorage.clear();
    vi.unstubAllGlobals();
  });

  async function forget() {
    fireEvent.click(await screen.findByRole("button", { name: "Forget this code" }));
    expect(screen.getByLabelText("Have an invite code?")).toBeTruthy();
    expect(localStorage.getItem("itr.invite")).toBeNull();
  }

  it("from the labs list, back to the invite box", async () => {
    at("/labs");
    expect(await screen.findByText(/5 of 6 games left/)).toBeTruthy();
    await forget();
  });

  it("from the labs list when the code no longer works", async () => {
    withInvite = false;
    at("/labs");
    await forget();
  });

  it("from a lab page, back to the invite box", async () => {
    at("/labs/example-lab");
    await forget();
  });
});
