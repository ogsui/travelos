# Incident runbook — wrong message sent

Use when a customer or supplier received a message that was wrong (wrong recipient, price, promise or draft).

1. **Stop the channel**: the owner turns OFF the relevant kill switch in `/controls` (or `PUT /admin/flags/{key}`) for the affected channel/account. Do not re-enable until the cause is understood.
2. **Preserve evidence**: note the channel message id, time, recipient, the draft/approval id and the approval decision. Do not edit or delete audit rows.
3. **Assess harm**: if the message quoted a wrong price, included another customer's data or made a legal/visa/refund promise, open a human task and follow the matching runbook (`incident-wrong-price.md`, `incident-data-leak.md`).
4. **Human remedy**: an authorized staff member contacts the recipient with a correction approved by the owner. The system never auto-sends an apology or correction.
5. **Root cause**: check whether the send bypassed consent/cap/window checks or an A1 approval was misused. Record findings in the incident log; open a backlog item for any code defect.
6. **Review**: owner records whether consent, approval or kill-switch rules need tightening. In `MODE=test`/`shadow` no real message is sent; this runbook applies once live channels are enabled.
