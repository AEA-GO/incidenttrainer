import { type ReactNode, useEffect } from "react";
import { Eyebrow, Page } from "../components/Layout";

// Where people write to have their data deleted. Empty until the lead decides it; the page
// reads correctly either way.
export const CONTACT: string = "";

// Every statement here must stay true to docs/contracts/data-model.md, the code and infra/.
const STORED: [what: string, why: string, howLong: string][] = [
  [
    "Your nickname",
    "To show it with your game and your results.",
    "Expires 30 days after you start the game.",
  ],
  [
    "Your invite code: its games used, whether it is switched on, and our note of who we gave it to",
    "To know who may play, to count games and to show a game only to the code that started it.",
    "No expiry date. It stays until we delete it, even if the code is switched off.",
  ],
  [
    "Your games: which lab, the score, and a count of games per day for each code",
    "To apply the daily limit and to mark the labs you have done.",
    "Games expire after 30 days, the daily count after 2 days.",
  ],
  [
    "Game events: the buttons you press, hints, chat replies, the status updates you type and the result",
    "To run and score the game, show your timeline and improve the labs.",
    "Expire about 30 days after they are saved.",
  ],
  [
    "Feedback you send after a game",
    "To improve the game.",
    "Expires 30 days after you send it.",
  ],
  [
    "Your email address, if you join the waitlist, with your consent, the version of the text you agreed to and the date",
    "To email you about getting access.",
    "Expires 30 days after you first join. Joining again before then does not extend it.",
  ],
];

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-10 border-t border-line pt-8">
      <h2 className="font-display text-xl font-black">{title}</h2>
      <div className="mt-3 space-y-3 text-sm text-muted">{children}</div>
    </section>
  );
}

export function Privacy({ contact = CONTACT }: { contact?: string }) {
  // Reached from a footer link, the page would otherwise open scrolled to the bottom.
  useEffect(() => {
    document.documentElement.scrollTop = 0;
  }, []);

  return (
    <Page>
      <article className="max-w-3xl py-16">
        <Eyebrow>Privacy</Eyebrow>
        <h1 className="mt-2 font-display text-4xl font-black">What we store about you</h1>
        <p className="mt-3 text-lg text-muted">
          There are no accounts. This is everything we keep, why, and for how long. It is stored with
          Amazon Web Services in Frankfurt, Germany.
        </p>

        <dl className="mt-10 space-y-6">
          {STORED.map(([what, why, howLong]) => (
            <div key={what} className="rounded border border-line bg-panel px-4 py-3">
              <dt className="font-display text-sm font-black">{what}</dt>
              <dd className="mt-1 text-sm text-muted">{why}</dd>
              <dd className="mt-1 font-mono text-xs text-muted">{howLong}</dd>
            </div>
          ))}
        </dl>

        <Section title="What “expires” means">
          <p>
            The database removes an expired entry on its own, usually within a few days of the date.
            Our database backups can still hold a removed entry for up to 35 more days.
          </p>
        </Section>

        <Section title="Cookies, your browser and analytics">
          <p>
            No analytics, no advertising and no tracking. The only cookie we set is the game cookie:
            it lets your browser reach your own game server and lasts at most 45 minutes.
          </p>
          <p>
            Your browser also keeps your invite code and nickname in its own storage on your device,
            so you don't have to type them again. The dashboards inside a game may keep display
            settings there too. Clearing this site's data removes them.
          </p>
        </Section>

        <Section title="IP addresses and server logs">
          <p>
            Our database and the logs we keep don't record your IP address. Amazon Web Services sees
            it to deliver the site, and during a game it is passed on to that game's server, which
            is deleted afterwards.
          </p>
          <p>
            Our server logs are for running the service and finding faults. They can hold times,
            game ids, lab names and versions, server ids and sizes, scores and grades, the 1 to 5
            rating from your feedback, the addresses of pages requested inside a game, why a request
            or a game start was refused, error messages and the first two characters of an invite
            code. They are kept for about 14 days.
          </p>
        </Section>

        <Section title="Asking us to delete your data">
          {contact ? (
            <p>
              Write to{" "}
              <a href={`mailto:${contact}`} className="text-text underline">
                {contact}
              </a>
              . For the waitlist, write from the address you signed up with. For game data, tell us
              your invite code. This is also how you take back your consent.
            </p>
          ) : (
            <p>
              We have not published a contact address for deletion requests yet. It will appear in
              this section. Until then, entries still expire as described above.
            </p>
          )}
        </Section>
      </article>
    </Page>
  );
}
