import { FlagToggle } from "@/components/flag-toggle";
import type { FlagItem } from "@/lib/flags";
import type { BoundFlagAction } from "@/lib/save";

export function ControlsScreen({
  action,
  canEdit,
  flags,
}: {
  action: BoundFlagAction;
  canEdit: boolean;
  flags: FlagItem[];
}) {
  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Operations</p>
        <h1>Kill switches</h1>
        <p className="lede">
          Every outbound capability is off until it is enabled here and in the deployment. Changing
          a switch never sends a message or spends money.
        </p>
      </header>

      {canEdit ? null : (
        <p className="form-hint" role="status">
          You can view the switches; only the owner can change them.
        </p>
      )}

      {flags.length === 0 ? (
        <p className="card">No kill switches were returned by the API.</p>
      ) : (
        <ul className="flag-list">
          {flags.map((flag) => (
            <li className="card flag-row" key={flag.key}>
              <header className="section-header">
                <h2>{flag.key}</h2>
                <span className={`pill ${flag.enabled ? "pill-high" : "pill-normal"}`}>
                  {flag.enabled ? "On" : "Off"}
                </span>
              </header>
              <p className="review-fineprint">{flag.note}</p>
              {flag.editable && canEdit ? (
                <FlagToggle action={action} enabled={flag.enabled} flagKey={flag.key} />
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
