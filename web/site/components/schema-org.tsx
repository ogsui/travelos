/** Minimal JSON-LD emitter; `<` is escaped so page text cannot break the script. */

export function SchemaOrg({ data }: { data: Record<string, unknown> }) {
  const json = JSON.stringify(data).replace(/</g, "\\u003c");
  return <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: json }} />;
}
