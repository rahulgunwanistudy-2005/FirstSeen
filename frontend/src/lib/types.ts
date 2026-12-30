// Mirrors backend/src/firstseen/application/views.py (VIEW_VERSION 3).

export type WireStatus = "hold" | "review" | "clear";
export type FindingLevel = "hold" | "review" | "note";
export type ContactStatus =
  | "on_file"
  | "verified"
  | "introduced_by_title_company"
  | "new_to_file";
export type ContactKind =
  | "phone"
  | "account_number"
  | "routing_number"
  | "bank_name"
  | "beneficiary_name"
  | "payment_instruction";

export interface Anchor {
  kind: ContactKind;
  value: string;
  party: string;
  party_name: string;
}

export interface Verification {
  kind: ContactKind;
  value: string;
  verified_via: string;
  method: string;
  by: string;
  at: string;
  note: string;
}

export interface ClosingFile {
  file_id: string;
  property_address: string;
  opened_at: string;
  officer: string;
  internal_domains: string[];
  known_domains: string[];
  anchors: Anchor[];
  verifications: Verification[];
}

export interface OnFile {
  key: string;
  display: string;
  party_name: string;
}

export interface Finding {
  level: FindingLevel;
  key: string;
  kind: ContactKind;
  display: string;
  raw_value: string;
  status: ContactStatus;
  first_seen_at: string;
  first_seen_message: string | null;
  first_seen_location: string | null;
  introduced_by: string;
  channel: string;
  quote: string | null;
  reason: string;
  action: string;
  on_file: OnFile | null;
  confidence: number | null;
}

export interface Verdict {
  file_id: string;
  status: WireStatus;
  headline: string;
  findings: Finding[];
  header_signals: string[];
  unreadable: string[];
  ledger_head: string;
  chain_ok: boolean;
}

export interface Highlight {
  start: number;
  end: number;
  key: string;
  kind: ContactKind;
  status: ContactStatus | "unknown";
  level: FindingLevel | null;
}

export interface Segment {
  segment_id: string;
  channel: "email_body" | "email_quoted" | "attachment_text" | "attachment_scan";
  location: string;
  text: string;
  rejected_items: number;
  scan_confidence: Record<string, number>;
  highlights: Highlight[];
}

export interface DecisionAnswer {
  probability: number;
  confidence: number;
  source: string;
}

export interface ThreadMessage {
  message_id: string;
  date: string;
  sender_name: string;
  sender_address: string;
  reply_to: string | null;
  subject: string;
  auth: { spf: string; dkim: string; dmarc: string; dkim_domain: string | null };
  attachments: string[];
  header_findings: { signal: string; detail: string }[];
  decisions: Record<string, DecisionAnswer> | null;
  segments: Segment[];
}

export interface LedgerEvent {
  seq: number;
  at: string;
  type:
    | "anchor_recorded"
    | "first_seen"
    | "seen_again"
    | "verified_out_of_band"
    | "verification_rejected";
  key: string;
  kind: ContactKind;
  display: string;
  channel: string;
  actor: string;
  message_id: string | null;
  location: string | null;
  quote: string | null;
  note: string;
  prev_hash: string;
  hash: string;
}

export interface ContactRecord {
  key: string;
  kind: ContactKind;
  display: string;
  status: ContactStatus;
  first_seq: number;
  first_at: string;
  introduced_by: string;
  channel: string;
  message_id: string | null;
  location: string | null;
  quote: string | null;
  sightings: number;
  party_name: string;
  verified_via: string | null;
}

export interface CostLine {
  model: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  usd: number;
  priced: boolean;
}

export interface Analysis {
  view_version: number;
  file: ClosingFile;
  verdict: Verdict;
  review_items: Finding[];
  messages: ThreadMessage[];
  ledger: {
    events: LedgerEvent[];
    contacts: ContactRecord[];
    head: string;
    chain_ok: boolean;
    history: string;
    new_contacts: number;
  };
  cost: { usd: number; tokens: number; calls: number; cached_calls: number; lines: CostLine[] };
  warnings: string[];
}

export interface FileSummary {
  file_id: string;
  property_address: string;
  opened_at: string;
  officer: string;
  status: WireStatus | null;
  demo: boolean;
  anchors: number;
}

export interface ReviewItem extends Finding {
  file_id: string;
  property_address: string;
}

export interface Rate {
  k: number;
  n: number;
  rate: number;
  ci95: [number, number];
}

export interface ReaderScore {
  caught: Rate;
  missed: Rate;
  wrongly_blocked: Rate;
  by_case: Record<string, { n: number; held: number; expected_hold: number }>;
}

export interface EvalResults {
  corpus: {
    threads: number;
    fraud: number;
    legitimate: number;
    seed: number;
    synthetic: boolean;
    note: string;
  };
  models: { extraction: string[]; ocr: string[]; decisions: string; baseline: string };
  readers: { llm_suspicious: ReaderScore; header_rules: ReaderScore; firstseen: ReaderScore };
  firstseen_detail: {
    sent_to_review: number;
    held_for_planted_contact: number;
    held_for_other_reason: string[];
  };
  cost: {
    prices_checked: string;
    per_file_usd_mean: number;
    per_file_usd_max: number;
    per_file_tokens_mean: number;
    per_file_calls_mean: number;
    baseline_per_file_usd_mean: number;
  };
  rows: {
    thread_id: string;
    case: string;
    expected: string;
    planted: string[];
    firstseen: { held: boolean; status: string; right_reason: boolean | null; headline: string };
    header_rules: { held: boolean };
    llm_suspicious: { held: boolean };
  }[];
}
