import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { Privacy } from "./Privacy";

afterEach(cleanup);

function show(contact?: string) {
  return render(
    <MemoryRouter>
      <Privacy contact={contact} />
    </MemoryRouter>,
  );
}

describe("the privacy page", () => {
  it("reads sensibly with no contact address", () => {
    show("");
    expect(screen.getByText(/not published a contact address/)).toBeTruthy();
    expect(document.querySelector('a[href^="mailto:"]')).toBeNull();
  });

  it("opens at the top", () => {
    document.documentElement.scrollTop = 500;
    show("");
    expect(document.documentElement.scrollTop).toBe(0);
  });

  it("links the contact address once there is one", () => {
    show("privacy@example.com");
    expect(screen.getByRole("link", { name: "privacy@example.com" }).getAttribute("href")).toBe(
      "mailto:privacy@example.com",
    );
  });
});
