import Link from "next/link";

import { DecisionForm } from "@/components/decision-form";
import type { DecisionAction } from "@/lib/decision";
import type { LineView, QuoteView, ReviewData } from "@/lib/review";

function Lines({ items }: { items: LineView[] }) {
  return (
    <ul className="review-lines">
      {items.map((item) => (
        <li key={`${item.kind}-${item.label}`}>
          <span className="tag">{item.kind}</span> {item.label}
          <span className="review-amount">{item.amount}</span>
        </li>
      ))}
    </ul>
  );
}

function PricePanel({ quote }: { quote: QuoteView }) {
  return (
    <section aria-labelledby="review-price" className="card review-section">
      <h2 id="review-price">Quote and price breakdown</h2>
      <dl className="meta">
        <div>
          <dt>Revision</dt>
          <dd>{quote.revision}</dd>
        </div>
        <div>
          <dt>State</dt>
          <dd>{quote.state}</dd>
        </div>
        <div>
          <dt>Customer total</dt>
          <dd>{quote.total}</dd>
        </div>
        <div>
          <dt>Expires</dt>
          <dd>{quote.expired ? `${quote.expires} — already expired` : quote.expires}</dd>
        </div>
        <div>
          <dt>Approval total matches revision</dt>
          <dd>{quote.requestedMatches === null ? "Not recorded" : quote.requestedMatches ? "Yes" : "No — check before deciding"}</dd>
        </div>
      </dl>

      <h3>Price bands</h3>
      <ul className="review-lines">
        {quote.pricing.bands.map((band) => (
          <li key={band.label}>
            {band.label}
            <span className="review-amount">{band.amount}</span>
          </li>
        ))}
      </ul>

      <h3>Cost, margin and tax lines</h3>
      <Lines items={quote.pricing.lines} />
      <h3>Quote lines</h3>
      <Lines items={quote.lines} />
      {quote.pricing.notes.length > 0 ? (
        <ul className="review-notes">
          {quote.pricing.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
      <p className="review-fineprint">{quote.pricing.versions}</p>
    </section>
  );
}

function DiffPanel({ diff }: { diff: NonNullable<QuoteView["diff"]> }) {
  return (
    <section aria-labelledby="review-diff" className="card review-section">
      <h2 id="review-diff">What changed in revision {diff.to}</h2>
      <p>
        Revision {diff.from}: {diff.before} → revision {diff.to}: {diff.after} ({diff.delta}) ·
        itinerary {diff.itineraryChanged ? "changed" : "unchanged"}
      </p>
      <ul className="review-lines">
        {diff.lines.map((line) => (
          <li key={`${line.change}-${line.description}`}>
            <span className="tag">{line.change}</span> {line.description}
            <span className="review-amount">{line.delta}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ItineraryPanel({ items }: { items: QuoteView["items"] }) {
  return (
    <section aria-labelledby="review-itinerary" className="card review-section">
      <h2 id="review-itinerary">Itinerary and supplier fare rules</h2>
      <ul className="review-items">
        {items.map((item, index) => (
          <li key={`${item.supplier}-${index}`}>
            <p>
              <span className="tag">{item.type}</span> {item.supplier} · {item.quantity} {item.basis}
              <span className="review-amount">{item.cost}</span>
            </p>
            {item.fare ? (
              <p className="review-fineprint">Supplier-stated, not a cancellation promise: {item.fare}</p>
            ) : (
              <p className="review-fineprint">No fare rules recorded for this item.</p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function ContextPanel({ review }: { review: ReviewData }) {
  return (
    <section aria-labelledby="review-context" className="card review-section">
      <h2 id="review-context">Original message vs extracted requirement</h2>
      {review.contextHidden ? (
        <p>Your role cannot see the customer conversation. The price above is still shown.</p>
      ) : (
        <>
          <h3>Extracted fields</h3>
          {review.fields.length === 0 ? (
            <p>No extraction was recorded for this inquiry.</p>
          ) : (
            <ul className="review-lines">
              {review.fields.map((field) => (
                <li key={field.name}>
                  {field.name}: {field.value}
                  {field.uncertain ? (
                    <span className="review-uncertain">
                      {field.confidence === null ? "no confidence recorded" : "low confidence"}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          {review.missing.length > 0 ? (
            <p className="review-uncertain">Missing: {review.missing.join(", ")}</p>
          ) : null}
          <h3>Original inbound messages</h3>
          {review.messages && review.messages.length > 0 ? (
            <ul className="review-items">
              {review.messages.map((message, index) => (
                <li key={`${message.at}-${index}`}>
                  <p className="review-fineprint">
                    {message.channel} · {message.at}
                  </p>
                  <p>{message.body}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p>No inbound messages were recorded.</p>
          )}
        </>
      )}
    </section>
  );
}

export function ReviewScreen({
  review,
  action,
}: {
  review: ReviewData;
  action: DecisionAction;
}) {
  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Approval · {review.level}</p>
        <h1>{review.actionType}</h1>
        <p className="lede">
          Requested {review.requested} · {review.status}
          {review.fourEyes ? ` · two-person review (${review.approvalsCount}/${review.approvalsNeeded})` : ""}
          {review.channel ? ` · ${review.channel}` : ""}
          {review.purpose ? ` · ${review.purpose}` : ""}
        </p>
        <Link href="/approvals">Back to queue</Link>
      </header>

      {review.note ? (
        <section aria-labelledby="review-note" className="card review-section">
          <h2 id="review-note">Review view unavailable</h2>
          <p>{review.note}</p>
          <p className="review-fineprint">Decisions are disabled until this subject can be shown.</p>
        </section>
      ) : null}

      <section aria-labelledby="review-facts" className="card review-section">
        <h2 id="review-facts">Request</h2>
        <dl className="meta">
          <div>
            <dt>Status</dt>
            <dd>{review.status}</dd>
          </div>
          <div>
            <dt>Decided</dt>
            <dd>{review.decided}</dd>
          </div>
          <div>
            <dt>Approvals</dt>
            <dd>
              {review.approvalsCount} of {review.approvalsNeeded}
            </dd>
          </div>
          {review.reason ? (
            <div>
              <dt>Reason</dt>
              <dd>{review.reason}</dd>
            </div>
          ) : null}
        </dl>
      </section>

      {review.quote ? <PricePanel quote={review.quote} /> : null}
      {review.quote?.diff ? <DiffPanel diff={review.quote.diff} /> : null}
      {review.quote ? <ItineraryPanel items={review.quote.items} /> : null}
      {review.quote ? <ContextPanel review={review} /> : null}

      {review.canDecide ? (
        <DecisionForm action={action} />
      ) : (
        <p className="review-fineprint">
          This approval cannot be decided from this screen while it is not pending or its subject
          is unavailable.
        </p>
      )}
    </div>
  );
}
