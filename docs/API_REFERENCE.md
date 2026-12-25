# TravelOS API reference

Generated from `create_app().openapi()` by `travelos api-reference`. Do not edit by hand; run `travelos api-reference --check` in CI to keep it current.

Service: **TravelOS** · Version: **0.1.0** · Paths: **87**

Authentication: `POST /auth/login` returns an access token; send it as `Authorization: Bearer <token>` on protected routes. Every route is tenant-scoped and governed by `docs/05_APPROVAL_MATRIX.md` and kill switches defaulting OFF.

## admin

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/admin/flags` | List Flags | - | - | `200` array[FlagOut] |
| PUT | `/admin/flags/{key}` | Update Flag | `key` (path) | application/json `FlagUpdate` | `200` FlagOut, `422` HTTPValidationError |

## ads

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/ads/campaigns` | List Campaigns | - | - | `200` array[AdCampaignOut] |
| GET | `/ads/conversions` | List Conversions | - | - | `200` array[AdConversionOut] |

## analytics

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/analytics/summary` | Analytics Summary | - | - | `200` AnalyticsOut |

## approvals

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/approvals` | List Approvals | `limit` (query), `status` (query) | - | `200` array[ApprovalOut], `422` HTTPValidationError |
| POST | `/approvals` | Submit Approval | - | application/json `ApprovalSubmitRequest` | `200` ApprovalSubmitResponse, `422` HTTPValidationError |
| GET | `/approvals/{request_id}` | Get Approval | `request_id` (path) | - | `200` ApprovalOut, `422` HTTPValidationError |
| POST | `/approvals/{request_id}/decision` | Decide Approval | `request_id` (path) | application/json `ApprovalDecisionRequest` | `200` ApprovalOut, `422` HTTPValidationError |
| GET | `/approvals/{request_id}/subject` | Get Approval Subject | `request_id` (path) | - | `200` ApprovalSubject, `422` HTTPValidationError |

## auth

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/auth/login` | Login | - | application/json `LoginRequest` | `200` LoginResponse, `422` HTTPValidationError |
| POST | `/auth/logout` | Logout | - | - | `204` - |
| GET | `/auth/me` | Me | - | - | `200` UserOut |
| POST | `/auth/mfa/enroll` | Enroll Mfa | - | application/json `MfaEnrollRequest` | `200` MfaEnrollResponse, `422` HTTPValidationError |

## autonomy

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/autonomy/policies` | List Policies | - | - | `200` array[AutonomyPolicyOut] |
| PUT | `/autonomy/policies/{action_type}` | Update Policy | `action_type` (path) | application/json `AutonomyPolicyUpdate` | `200` AutonomyPolicyOut, `422` HTTPValidationError |

## billing

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/billing/invoices` | List Invoices | `booking_id` (query), `limit` (query) | - | `200` array[InvoiceOut], `422` HTTPValidationError |
| POST | `/billing/invoices` | Create Invoice | - | application/json `InvoiceIn` | `200` InvoiceOut, `422` HTTPValidationError |
| GET | `/billing/invoices/{invoice_id}` | Get Invoice | `invoice_id` (path) | - | `200` InvoiceOut, `422` HTTPValidationError |
| POST | `/billing/invoices/{invoice_id}/issue` | Issue Invoice | `invoice_id` (path) | - | `200` InvoiceOut, `422` HTTPValidationError |
| POST | `/billing/invoices/{invoice_id}/render` | Render Invoice | `invoice_id` (path) | - | `200` any, `422` HTTPValidationError |
| POST | `/billing/invoices/{invoice_id}/submit` | Submit Invoice | `invoice_id` (path) | - | `200` InvoiceOut, `422` HTTPValidationError |
| POST | `/billing/invoices/{invoice_id}/void` | Void Invoice | `invoice_id` (path) | application/json `VoidIn` | `200` InvoiceOut, `422` HTTPValidationError |

## bookings

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/bookings` | List Bookings | `limit` (query) | - | `200` array[BookingOut], `422` HTTPValidationError |
| POST | `/bookings` | Create Booking | - | application/json `CreateIn` | `200` BookingOut, `422` HTTPValidationError |
| GET | `/bookings/{booking_id}` | Get Booking | `booking_id` (path) | - | `200` BookingOut, `422` HTTPValidationError |
| POST | `/bookings/{booking_id}/confirm` | Confirm Booking | `booking_id` (path) | - | `200` BookingOut, `422` HTTPValidationError |
| POST | `/bookings/{booking_id}/documents` | Attach Documents | `booking_id` (path) | application/json `DocumentsIn` | `200` BookingOut, `422` HTTPValidationError |
| POST | `/bookings/{booking_id}/hold` | Hold Booking | `booking_id` (path) | application/json `KeyIn` | `200` ResultOut, `422` HTTPValidationError |
| POST | `/bookings/{booking_id}/revalidate` | Revalidate Booking | `booking_id` (path) | application/json `RevalidateIn` | `200` BookingOut, `422` HTTPValidationError |
| POST | `/bookings/{booking_id}/supplier-payments` | Record Supplier Payment | `booking_id` (path) | application/json `SupplierPaymentIn` | `200` PaymentOut, `422` HTTPValidationError |
| POST | `/bookings/{booking_id}/ticket` | Ticket Booking | `booking_id` (path) | application/json `KeyIn` | `200` ResultOut, `422` HTTPValidationError |

## channels

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/channels/web-form` | Submit Web Form | - | application/json `WebFormSubmissionIn` | `202` WebFormSubmissionOut, `422` HTTPValidationError |
| GET | `/channels/whatsapp/webhook` | Verify Webhook | `hub.challenge` (query), `hub.mode` (query), `hub.verify_token` (query) | - | `200` any, `422` HTTPValidationError |
| POST | `/channels/whatsapp/webhook` | Receive Webhook | `x-hub-signature-256` (header) | - | `200` WhatsAppWebhookResponse, `422` HTTPValidationError |
| GET | `/crm/timeline` | Get Timeline | `channel` (query), `contact_id` (query), `conversation_id` (query), `customer_id` (query), `limit` (query) | - | `200` array[TimelineMessageOut], `422` HTTPValidationError |

## crm

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/crm/consents` | Grant Consent | - | application/json `ConsentGrantIn` | `201` ConsentOut, `422` HTTPValidationError |
| POST | `/crm/consents/{consent_id}/withdraw` | Withdraw Consent | `consent_id` (path) | - | `200` ConsentOut, `422` HTTPValidationError |
| GET | `/crm/contacts/{contact_id}/can-send` | Can Send | `channel` (query), `contact_id` (path), `purpose` (query) | - | `200` CanSendOut, `422` HTTPValidationError |
| GET | `/crm/customers` | List Customers | `limit` (query), `offset` (query) | - | `200` array[CustomerOut], `422` HTTPValidationError |
| POST | `/crm/customers` | Create Customer | - | application/json `CustomerIn` | `201` CustomerOut, `422` HTTPValidationError |
| GET | `/crm/customers/{customer_id}` | Get Customer | `customer_id` (path) | - | `200` CustomerOut, `422` HTTPValidationError |
| GET | `/crm/customers/{customer_id}/contacts` | List Contacts | `customer_id` (path) | - | `200` array[ContactOut], `422` HTTPValidationError |
| POST | `/crm/customers/{customer_id}/contacts` | Create Contact | `customer_id` (path) | application/json `ContactIn` | `201` ContactOut, `422` HTTPValidationError |
| GET | `/crm/customers/{customer_id}/travellers` | List Travellers | `customer_id` (path) | - | `200` array[TravellerOut], `422` HTTPValidationError |
| POST | `/crm/customers/{customer_id}/travellers` | Create Traveller | `customer_id` (path) | application/json `TravellerIn` | `201` TravellerOut, `422` HTTPValidationError |
| POST | `/crm/imports/apply/{approval_id}` | Apply Customer Import | `approval_id` (path) | application/json `CRMImportIn` | `200` CRMImportResultOut, `422` HTTPValidationError |
| POST | `/crm/imports/preview` | Preview Customer Import | - | application/json `CRMImportIn` | `200` CRMImportPreviewOut, `422` HTTPValidationError |
| POST | `/crm/merges/apply/{approval_id}` | Apply Customer Merge | `approval_id` (path) | - | `200` CustomerMergeApplyOut, `422` HTTPValidationError |
| POST | `/crm/merges/preview` | Preview Customer Merge | - | application/json `CustomerMergeIn` | `200` CustomerMergePreviewOut, `422` HTTPValidationError |
| POST | `/crm/merges/{approval_id}/undo` | Undo Customer Merge | `approval_id` (path) | - | `200` CustomerMergeUndoOut, `422` HTTPValidationError |

## documents

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/documents/bundles` | Create Bundle | - | application/json `BundleIn` | `200` BundleOut, `422` HTTPValidationError |
| GET | `/documents/bundles/{bundle_id}` | Get Bundle | `bundle_id` (path) | - | `200` BundleOut, `422` HTTPValidationError |
| POST | `/documents/bundles/{bundle_id}/check` | Check Bundle | `bundle_id` (path) | - | `200` CheckOut, `422` HTTPValidationError |
| POST | `/documents/bundles/{bundle_id}/delivery` | Request Delivery | `bundle_id` (path) | application/json `DeliveryIn` | `200` DeliveryOut, `422` HTTPValidationError |
| POST | `/documents/bundles/{bundle_id}/links` | Issue Link | `bundle_id` (path) | application/json `travelos__api__routes__documents__LinkIn` | `200` travelos__api__routes__documents__LinkOut, `422` HTTPValidationError |
| POST | `/documents/bundles/{bundle_id}/render` | Render Bundle | `bundle_id` (path) | - | `200` any, `422` HTTPValidationError |
| POST | `/documents/links/{link_id}/revoke` | Revoke Link | `link_id` (path) | - | `200` BundleOut, `422` HTTPValidationError |
| GET | `/public/documents/{token}` | Read Portal | `token` (path) | - | `200` object, `422` HTTPValidationError |

## drafts

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/drafts` | List Drafts | `inquiry_id` (query), `kind` (query), `limit` (query), `status` (query) | - | `200` array[DraftOut], `422` HTTPValidationError |
| PATCH | `/drafts/{draft_id}` | Edit Draft | `draft_id` (path) | application/json `DraftEditRequest` | `200` DraftOut, `422` HTTPValidationError |

## human-tasks

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/human-tasks` | List Human Tasks | `limit` (query), `status` (query), `task_type` (query) | - | `200` array[HumanTaskOut], `422` HTTPValidationError |

## inquiries

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/inquiries` | List Inquiries | `customer_id` (query), `limit` (query), `state` (query) | - | `200` array[InquirySummaryOut], `422` HTTPValidationError |
| POST | `/inquiries` | Create Inquiry | - | application/json `InquiryCreateIn` | `201` InquiryOut, `422` HTTPValidationError |
| GET | `/inquiries/{inquiry_id}` | Get Inquiry | `inquiry_id` (path) | - | `200` InquiryOut, `422` HTTPValidationError |
| POST | `/inquiries/{inquiry_id}/clarify` | Clarify Inquiry | `inquiry_id` (path) | application/json `ClarifyIn` | `200` ClarifyOut, `422` HTTPValidationError |
| POST | `/inquiries/{inquiry_id}/parse` | Parse Inquiry | `inquiry_id` (path) | application/json `ParseIn` | `200` ParseOut, `422` HTTPValidationError |

## ops

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/health` | Health | - | - | `200` HealthResponse |
| GET | `/metrics` | Metrics | - | - | `200` any |
| GET | `/ready` | Ready | - | - | `200` ReadyResponse |

## payments

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/payments/links` | Request Link | - | application/json `travelos__api__routes__payments__LinkIn` | `200` travelos__api__routes__payments__LinkOut, `422` HTTPValidationError |
| GET | `/payments/links/{link_id}` | Get Link | `link_id` (path) | - | `200` travelos__api__routes__payments__LinkOut, `422` HTTPValidationError |
| GET | `/payments/refunds` | List Refunds | `limit` (query), `link_id` (query) | - | `200` array[RefundOut], `422` HTTPValidationError |
| POST | `/payments/refunds` | Request Refund | - | application/json `RefundIn` | `200` RefundOut, `422` HTTPValidationError |
| POST | `/payments/refunds/{refund_id}/executed` | Mark Refund Executed | `refund_id` (path) | - | `200` RefundOut, `422` HTTPValidationError |
| POST | `/payments/schedules` | Create Schedule | - | application/json `ScheduleIn` | `200` ScheduleOut, `422` HTTPValidationError |
| POST | `/payments/webhook` | Payment Webhook | - | - | `200` WebhookOut |

## pilot

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/pilot/channels` | Record Channel Stage | - | application/json `ChannelStageIn` | `200` object, `422` HTTPValidationError |
| POST | `/pilot/checklist` | Sign Checklist | - | application/json `ChecklistIn` | `200` object, `422` HTTPValidationError |
| GET | `/pilot/monitoring` | Pilot Monitoring | - | - | `200` object |
| GET | `/pilot/status` | Pilot Status | - | - | `200` object |

## privacy

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/privacy/customers/{customer_id}/erase` | Request Customer Erasure | `customer_id` (path) | application/json `PrivacyReasonIn` | `200` PrivacyRequestOut, `422` HTTPValidationError |
| POST | `/privacy/customers/{customer_id}/export` | Request Customer Export | `customer_id` (path) | application/json `PrivacyReasonIn` | `200` PrivacyRequestOut, `422` HTTPValidationError |
| POST | `/privacy/erasures/apply/{approval_id}` | Apply Customer Erasure | `approval_id` (path) | - | `200` PrivacyErasureOut, `422` HTTPValidationError |
| POST | `/privacy/exports/apply/{approval_id}` | Apply Customer Export | `approval_id` (path) | - | `200` PrivacyExportOut, `422` HTTPValidationError |

## public-quotes

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/public/quotes/{token}` | Read Quote Link | `token` (path) | - | `200` QuoteLinkOut, `422` HTTPValidationError |
| POST | `/public/quotes/{token}/accept` | Accept Quote Link | `token` (path) | application/json `QuoteAcceptIn` | `200` QuoteAcceptedOut, `422` HTTPValidationError |
| GET | `/public/quotes/{token}/document` | Read Quote Document | `token` (path) | - | `200` string, `422` HTTPValidationError |

## quotes

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| POST | `/quotes/price-overrides` | Record Price Override | - | application/json `PriceOverrideIn` | `201` PriceOverrideOut, `422` HTTPValidationError |

## seo

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/seo/pages` | List Published Pages | - | - | `200` array[SeoPageOut] |

## shadow

| Method | Path | Summary | Parameters | Request | Responses |
|---|---|---|---|---|---|
| GET | `/shadow/feedback` | List Feedback | - | - | `200` array[ShadowFeedbackOut] |
| GET | `/shadow/go-no-go` | Get Go No Go | - | - | `200` ShadowGoNoGoStateOut |
| POST | `/shadow/go-no-go` | Sign Go No Go | - | application/json `GoNoGoIn` | `200` ShadowGoNoGoOut, `422` HTTPValidationError |
| GET | `/shadow/intakes` | List Intakes | - | - | `200` array[ShadowIntakeOut] |
| POST | `/shadow/intakes` | Create Intake | - | application/json `IntakeIn` | `200` ShadowIntakeCreateOut, `422` HTTPValidationError |
| POST | `/shadow/intakes/{intake_id}/feedback` | Record Feedback | `intake_id` (path) | application/json `FeedbackIn` | `200` ShadowFeedbackOut, `422` HTTPValidationError |
| GET | `/shadow/reports` | List Weekly Reports | - | - | `200` array[ShadowWeeklyReportOut] |
| POST | `/shadow/reports` | Generate Weekly Report | - | application/json `WeeklyReportIn` | `200` ShadowWeeklyReportGenerateOut, `422` HTTPValidationError |
| GET | `/shadow/reports/{report_id}` | Get Weekly Report | `report_id` (path) | - | `200` ShadowWeeklyReportOut, `422` HTTPValidationError |
