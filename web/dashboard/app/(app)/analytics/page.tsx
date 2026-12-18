import { apiRequest } from "@/lib/api";
import { currentSession, getSessionToken } from "@/lib/session";

type Row = Record<string, string | number | boolean | null>;
type Summary = {
  revenue_paise: number;
  margin_paise: number | null;
  margin_bps: number | null;
  product_mix: Row[];
  funnel: Row[];
  lead_sources: Row[];
  destinations: Row[];
  campaign_roi: Row[];
  repeat_rate_bps: number | null;
  agent_performance: Row[];
  outstanding_payments: Row[];
  response_times: Row[];
};

function Table({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <section aria-labelledby={`section-${title.replace(/\s+/g, "-").toLowerCase()}`} className="card">
      <h2 id={`section-${title.replace(/\s+/g, "-").toLowerCase()}`}>{title}</h2>
      {rows.length === 0 ? (
        <p>No data recorded.</p>
      ) : (
        <ul className="plain-list">
          {rows.map((row, index) => (
            <li key={index}>
              {Object.entries(row)
                .map(([key, value]) => `${key}: ${value ?? "—"}`)
                .join(" · ")}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default async function AnalyticsPage() {
  const session = await currentSession();
  if (session.kind !== "ok") {
    return null;
  }
  const token = await getSessionToken();
  let summary: Summary | null = null;
  if (token !== null) {
    try {
      summary = await apiRequest<Summary>("/analytics/summary", { token });
    } catch {
      summary = null;
    }
  }

  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Analytics</p>
        <h1>Operations overview</h1>
        <p className="lede">
          Deterministic read models over operational tables. Totals come from the append-only
          ledger; margin figures appear only for finance roles.
        </p>
      </header>

      {summary === null ? (
        <p className="note">Analytics data is unavailable. No figures are shown.</p>
      ) : (
        <div className="stack">
          <section aria-label="Headline figures" className="grid">
            <article className="card">
              <h2>Revenue</h2>
              <p>{summary.revenue_paise} paise</p>
            </article>
            <article className="card">
              <h2>Margin</h2>
              <p>
                {summary.margin_paise === null ? "Not visible for this role" : `${summary.margin_paise} paise`}
              </p>
            </article>
            <article className="card">
              <h2>Repeat rate</h2>
              <p>{summary.repeat_rate_bps === null ? "—" : `${summary.repeat_rate_bps} bps`}</p>
            </article>
          </section>
          <Table title="Revenue by product" rows={summary.product_mix} />
          <Table title="Conversion funnel" rows={summary.funnel} />
          <Table title="Lead sources" rows={summary.lead_sources} />
          <Table title="Destinations" rows={summary.destinations} />
          <Table title="Campaign ROI" rows={summary.campaign_roi} />
          <Table title="Agent performance" rows={summary.agent_performance} />
          <Table title="Outstanding payments" rows={summary.outstanding_payments} />
          <Table title="Response times" rows={summary.response_times} />
        </div>
      )}
    </div>
  );
}
