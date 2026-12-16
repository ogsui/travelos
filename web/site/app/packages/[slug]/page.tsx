import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { WhatsAppLink } from "@/components/whatsapp-link";
import { PACKAGES, PLACEHOLDER_NOTE, packageBySlug } from "@/lib/content";

type PageProps = { params: Promise<{ slug: string }> };

export function generateStaticParams() {
  return PACKAGES.map((item) => ({ slug: item.slug }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { slug } = await params;
  const item = packageBySlug(slug);
  if (item === undefined) {
    return { title: "Package not found" };
  }
  return {
    title: item.title,
    description: item.summary,
    alternates: { canonical: `/packages/${item.slug}` },
  };
}

export default async function PackagePage({ params }: PageProps) {
  const { slug } = await params;
  const item = packageBySlug(slug);
  if (item === undefined) {
    notFound();
  }

  return (
    <div className="page stack-lg">
      <nav aria-label="Breadcrumb" className="breadcrumb">
        <Link href="/packages">Packages</Link> <span aria-hidden="true">/</span> {item.title}
      </nav>

      <header className="page-header">
        <p className="eyebrow">{item.nights} nights</p>
        <h1>{item.title}</h1>
        <p className="lede">{item.summary}</p>
      </header>

      <p className="note" role="note">
        {PLACEHOLDER_NOTE}
      </p>

      <section aria-labelledby="includes-title">
        <h2 id="includes-title">Placeholder inclusions</h2>
        <ul className="plain-list">
          {item.includes.map((entry) => (
            <li key={entry}>{entry}</li>
          ))}
        </ul>
      </section>

      <p className="price-note">{item.priceNote}</p>

      <WhatsAppLink message={`Hello, I would like to ask about ${item.title}.`} />
    </div>
  );
}
