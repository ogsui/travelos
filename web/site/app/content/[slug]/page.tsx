import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { SchemaOrg } from "@/components/schema-org";
import { publishedPages } from "@/lib/seo-pages";
import { PLACEHOLDER_NOTE } from "@/lib/site";

type PageProps = { params: Promise<{ slug: string }> };

export async function generateStaticParams() {
  const pages = await publishedPages();
  return pages.map((page) => ({ slug: page.slug }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { slug } = await params;
  const page = (await publishedPages()).find((item) => item.slug === slug);
  if (page === undefined) {
    return { title: "Page not found" };
  }
  return {
    title: page.title,
    description: page.body.slice(0, 160),
    alternates: { canonical: `/content/${page.slug}` },
  };
}

export default async function ContentPage({ params }: PageProps) {
  const { slug } = await params;
  const page = (await publishedPages()).find((item) => item.slug === slug);
  if (page === undefined) {
    notFound();
  }

  const schema = {
    "@context": "https://schema.org",
    "@type": "Article",
    headline: page.title,
    articleSection: page.kind,
    dateModified: page.updated_at,
  };

  return (
    <div className="page stack-lg">
      <SchemaOrg data={schema} />
      <nav aria-label="Breadcrumb" className="breadcrumb">
        <Link href="/">Home</Link> <span aria-hidden="true">/</span> {page.title}
      </nav>
      <header className="page-header">
        <p className="eyebrow">{page.kind.replace(/_/g, " ")}</p>
        <h1>{page.title}</h1>
      </header>
      <section aria-label="Page content">
        <p className="content-body">{page.body}</p>
      </section>
      <section aria-labelledby="sources-title">
        <h2 id="sources-title">Sources</h2>
        <ul className="plain-list">
          {page.sources.map((source) => (
            <li key={source}>{source}</li>
          ))}
        </ul>
      </section>
      <p className="note" role="note">
        {PLACEHOLDER_NOTE}
      </p>
    </div>
  );
}
