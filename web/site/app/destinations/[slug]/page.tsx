import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { WhatsAppLink } from "@/components/whatsapp-link";
import {
  DESTINATIONS,
  PLACEHOLDER_NOTE,
  destinationBySlug,
  packagesForDestination,
} from "@/lib/content";

type PageProps = { params: Promise<{ slug: string }> };

export function generateStaticParams() {
  return DESTINATIONS.map((destination) => ({ slug: destination.slug }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { slug } = await params;
  const destination = destinationBySlug(slug);
  if (destination === undefined) {
    return { title: "Destination not found" };
  }
  return {
    title: destination.name,
    description: destination.summary,
    alternates: { canonical: `/destinations/${destination.slug}` },
  };
}

export default async function DestinationPage({ params }: PageProps) {
  const { slug } = await params;
  const destination = destinationBySlug(slug);
  if (destination === undefined) {
    notFound();
  }

  const related = packagesForDestination(destination.slug);

  return (
    <div className="page stack-lg">
      <nav aria-label="Breadcrumb" className="breadcrumb">
        <Link href="/destinations">Destinations</Link> <span aria-hidden="true">/</span>{" "}
        {destination.name}
      </nav>

      <header className="page-header">
        <p className="eyebrow">{destination.region}</p>
        <h1>{destination.name}</h1>
        <p className="lede">{destination.summary}</p>
      </header>

      <p className="note" role="note">
        {PLACEHOLDER_NOTE}
      </p>

      <section aria-labelledby="highlights-title">
        <h2 id="highlights-title">Placeholder highlights</h2>
        <ul className="plain-list">
          {destination.highlights.map((highlight) => (
            <li key={highlight}>{highlight}</li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="related-title">
        <h2 id="related-title">Placeholder packages</h2>
        {related.length === 0 ? (
          <p>No placeholder packages for this destination yet.</p>
        ) : (
          <ul className="plain-list">
            {related.map((item) => (
              <li key={item.slug}>
                <Link href={`/packages/${item.slug}`}>{item.title}</Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <WhatsAppLink message={`Hello, I would like to ask about ${destination.name}.`} />
    </div>
  );
}
