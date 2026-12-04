import { useState } from "react";
import { Link } from "react-router";
import { ApiError, api } from "../lib/api";
import { Button, Notice } from "./Layout";

// What the person agrees to. Change it together with CONSENT_TEXT_VERSION in
// api/src/itr_api/waitlist.py, which is what gets stored.
export const CONSENT_TEXT =
  "I agree that IncidentTrainer stores my email address to email me about getting access. The entry expires after 30 days.";

// The same simple check as the API: it has the last word.
const EMAIL = /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$/;

export function Waitlist() {
  const [email, setEmail] = useState("");
  const [consent, setConsent] = useState(false);
  const [trap, setTrap] = useState("");
  const [state, setState] = useState<"open" | "sending" | "sent">("open");
  const [problem, setProblem] = useState("");

  async function join(event: React.FormEvent) {
    event.preventDefault();
    const address = email.trim();
    if (address.length > 254 || !EMAIL.test(address)) return setProblem("Enter a valid email address.");
    if (!consent) return setProblem("Tick the box to join the list.");
    setState("sending");
    setProblem("");
    try {
      await api.joinWaitlist(address, consent, trap);
      setState("sent");
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : "Couldn't send it. Try again.");
      setState("open");
    }
  }

  if (state === "sent") {
    return (
      <div role="status">
        <Notice>
          <span className="text-good">● You're on the list.</span>
        </Notice>
      </div>
    );
  }
  return (
    <form onSubmit={join} noValidate className="max-w-md">
      <label htmlFor="waitlist-email" className="font-display text-sm font-bold">
        Your email
      </label>
      <div className="mt-2 flex flex-col gap-2 sm:flex-row">
        <input
          id="waitlist-email"
          type="email"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            setProblem("");
          }}
          placeholder="you@example.com"
          autoComplete="email"
          maxLength={254}
          className="min-w-0 rounded border border-line bg-panel px-3 py-2.5 text-sm placeholder:text-faint sm:flex-1"
        />
        <Button type="submit" disabled={state === "sending"}>
          {state === "sending" ? "Sending…" : "Join the waitlist"}
        </Button>
      </div>
      <label className="mt-3 flex items-start gap-2 text-sm text-muted">
        <input
          type="checkbox"
          checked={consent}
          onChange={(e) => {
            setConsent(e.target.checked);
            setProblem("");
          }}
          className="mt-1 accent-accent"
        />
        <span>{CONSENT_TEXT}</span>
      </label>
      {/* Honeypot: people never see or reach it; bots that fill every field give themselves away. */}
      <div aria-hidden="true" className="absolute -left-[10000px] h-px w-px overflow-hidden">
        <input
          name="referral_note"
          value={trap}
          onChange={(e) => setTrap(e.target.value)}
          tabIndex={-1}
          autoComplete="off"
        />
      </div>
      {problem && (
        <p role="alert" className="mt-3 text-sm text-bad">
          {problem}
        </p>
      )}
      <p className="mt-3 text-xs text-faint">
        <Link to="/privacy" className="underline hover:text-text">
          What we store and how to have it deleted
        </Link>
      </p>
    </form>
  );
}
