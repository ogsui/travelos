import { formatPaise } from "@/lib/operations";
import type { OperationsData } from "@/lib/operations-state";

export function OperationsScreen({ data }: { data: OperationsData }) {
  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Operations</p>
        <h1>Bookings &amp; invoices</h1>
        <p className="lede">
          Read-only record of stored bookings and invoices. This screen cannot book, ticket, pay,
          issue, void or send anything; those actions stay behind the approval matrix and human
          operators.
        </p>
      </header>

      <section aria-labelledby="operations-bookings-heading" className="stack">
        <header className="section-header">
          <h2 id="operations-bookings-heading">Bookings</h2>
          <span className="count">{data.bookings.length}</span>
        </header>
        {data.bookingsDenied ? (
          <p className="card">Your role cannot view bookings.</p>
        ) : data.bookings.length === 0 ? (
          <p className="card">No booking records exist yet.</p>
        ) : (
          <div className="card table-scroll">
            <table className="pilot-table">
              <thead>
                <tr>
                  <th scope="col">State</th>
                  <th scope="col">Supplier</th>
                  <th scope="col">Travellers</th>
                  <th scope="col">Stored total</th>
                  <th scope="col">References</th>
                  <th scope="col">Confirmed</th>
                </tr>
              </thead>
              <tbody>
                {data.bookings.map((row) => (
                  <tr key={row.id}>
                    <td>{row.state}</td>
                    <td>{row.supplier}</td>
                    <td>{row.traveller_count}</td>
                    <td>{formatPaise(row.total_paise, row.currency)}</td>
                    <td>
                      {[row.hold_ref, row.booking_ref, row.ticket_ref, row.voucher_ref]
                        .filter(Boolean)
                        .join(" · ") || "—"}
                    </td>
                    <td>{row.confirmed_at ? row.confirmed_at.slice(0, 16).replace("T", " ") + " UTC" : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="operations-invoices-heading" className="stack">
        <header className="section-header">
          <h2 id="operations-invoices-heading">Invoices</h2>
          <span className="count">{data.invoices.length}</span>
        </header>
        {data.invoicesDenied ? (
          <p className="card">Your role cannot view invoices.</p>
        ) : data.invoices.length === 0 ? (
          <p className="card">No invoice records exist yet.</p>
        ) : (
          <div className="card table-scroll">
            <table className="pilot-table">
              <thead>
                <tr>
                  <th scope="col">Number</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Status</th>
                  <th scope="col">Total</th>
                  <th scope="col">Issued</th>
                </tr>
              </thead>
              <tbody>
                {data.invoices.map((row) => (
                  <tr key={row.id}>
                    <td>
                      {row.series}/{row.financial_year}/{row.number}
                    </td>
                    <td>{row.kind}</td>
                    <td>{row.status}</td>
                    <td>{formatPaise(row.total_paise, row.currency)}</td>
                    <td>{row.issued_at ? row.issued_at.slice(0, 16).replace("T", " ") + " UTC" : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
