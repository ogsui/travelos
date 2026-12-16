import Link from "next/link";

import { WhatsAppLink } from "@/components/whatsapp-link";
import { DESTINATIONS, PLACEHOLDER_NOTE } from "@/lib/content";

export default function HomePage() {
  return (
    <div className="page stack-lg">
      <section aria-labelledby="hero-title" className="hero">
        <p className="eyebrow">Placeholder public site</p>
        <h1 id="hero-title">Family holidays, planned by people who know the details</h1>
        <p className="lede">
          This is synthetic placeholder copy. Destination guides, packages and enquiry handling are
          being built; nothing here is approved for launch.
        </p>
        <div className="cta-row">
          <Link className="button" href="/packages">
            Browse placeholder packages
          </Link>
          <Link className="button button-secondary" href="/inquiry">
            Send an enquiry
          </Link>
          <WhatsAppLink message="Hello, I would like help planning a family holiday." />
        </div>
      </section>

      <p className="note" role="note">
        {PLACEHOLDER_NOTE}
      </p>

      <section aria-labelledby="destinations-title">
        <div className="section-header">
          <h2 id="destinations-title">Placeholder destinations</h2>
          <Link href="/destinations">View all destinations</Link>
        </div>
        <ul className="card-grid">
          {DESTINATIONS.map((destination) => (
            <li className="card" key={destination.slug}>
              <h3>
                <Link href={`/destinations/${destination.slug}`}>{destination.name}</Link>
              </h3>
              <p className="muted">{destination.region}</p>
              <p>{destination.summary}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
