import type { ContactKind, ContactStatus, WireStatus } from "./types";

const dateFmt = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  timeZone: "America/Chicago",
});
const timeFmt = new Intl.DateTimeFormat("en-US", {
  hour: "numeric",
  minute: "2-digit",
  timeZone: "America/Chicago",
});

export function day(iso: string): string {
  return dateFmt.format(new Date(iso));
}

export function when(iso: string): string {
  const d = new Date(iso);
  return `${dateFmt.format(d)}, ${timeFmt.format(d).toLowerCase()}`;
}

export const KIND_LABEL: Record<ContactKind, string> = {
  phone: "Phone",
  account_number: "Account",
  routing_number: "Routing",
  bank_name: "Bank",
  beneficiary_name: "Beneficiary",
  payment_instruction: "Instruction",
};

export const STATUS_LABEL: Record<ContactStatus, string> = {
  on_file: "On file",
  verified: "Verified by call",
  introduced_by_title_company: "From your office",
  new_to_file: "New to this file",
};

export const WIRE_LABEL: Record<WireStatus, string> = {
  hold: "Wire held",
  review: "Needs review",
  clear: "Clear to release",
};

export const CHANNEL_LABEL: Record<string, string> = {
  file_opening: "file opening",
  email_body: "email",
  email_quoted: "quoted history",
  attachment_text: "PDF attachment",
  attachment_scan: "scanned PDF",
  out_of_band: "phone call",
};

export const PARTY_LABEL: Record<string, string> = {
  title_company: "Title company",
  seller: "Seller",
  buyer: "Buyer",
  lender: "Lender",
  real_estate_agent: "Agent",
  attorney: "Attorney",
  bank: "Bank",
  unknown: "Unknown",
};

export function pct(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function shortHash(hash: string): string {
  return `${hash.slice(0, 8)}…${hash.slice(-4)}`;
}
