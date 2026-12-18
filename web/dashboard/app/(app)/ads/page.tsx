import { apiRequest } from "@/lib/api";
import { currentSession, getSessionToken } from "@/lib/session";

type Campaign = {
  id: string;
  platform: string;
  name: string;
  status: string;
  daily_cap_paise: number;
  monthly_cap_paise: number;
  currency: string;
};

type Conversion = {
  id: string;
  booking_id: string;
  campaign_id: string;
  value_paise: number;
  currency: string;
  attribution_key: string;
  status: string;
};

export default async function AdsPage() {
  const session = await currentSession();
  if (session.kind !== "ok") {
    return null;
  }
  const token = await getSessionToken();
  let campaigns: Campaign[] = [];
  let conversions: Conversion[] = [];
  let unavailable = token === null;
  if (token !== null) {
    try {
      [campaigns, conversions] = await Promise.all([
        apiRequest<Campaign[]>("/ads/campaigns", { token }),
        apiRequest<Conversion[]>("/ads/conversions", { token }),
      ]);
    } catch {
      unavailable = true;
    }
  }

  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Paid ads</p>
        <h1>Campaigns and conversions</h1>
        <p className="lede">
          Read-only view. Campaigns require A1 approval; budget increases are owner-only and spend
          caps are enforced in code. All adapters here are mocks.
        </p>
      </header>

      {unavailable && <p className="note">Ads data is unavailable. No changes were made.</p>}

      <section aria-labelledby="campaigns-title" className="card">
        <h2 id="campaigns-title">Campaigns</h2>
        {campaigns.length === 0 ? (
          <p>No campaigns recorded.</p>
        ) : (
          <ul className="plain-list">
            {campaigns.map((campaign) => (
              <li key={campaign.id}>
                <strong>{campaign.name}</strong> — {campaign.platform} · {campaign.status} · daily cap{" "}
                {campaign.currency} {campaign.daily_cap_paise} paise
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="conversions-title" className="card">
        <h2 id="conversions-title">Offline conversions</h2>
        {conversions.length === 0 ? (
          <p>No conversions recorded.</p>
        ) : (
          <ul className="plain-list">
            {conversions.map((conversion) => (
              <li key={conversion.id}>
                Booking {conversion.booking_id} — {conversion.currency} {conversion.value_paise}{" "}
                paise · {conversion.status} · key {conversion.attribution_key.slice(0, 12)}…
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
