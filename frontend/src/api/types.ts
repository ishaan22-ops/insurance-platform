// Shapes mirror services/<name>/specs/api-spec.md. Money is a 2-dp string, dates ISO strings.

export type Role = "CUSTOMER" | "ADJUSTER" | "ADMIN" | "SYSTEM";

export interface Address {
  line1: string;
  line2?: string | null;
  city: string;
  state: string;
  pincode: string;
}

export interface Customer {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  date_of_birth: string | null;
  address: Address | null;
  driving_licence_number: string | null;
  role: Role;
  created_at: string;
  updated_at: string;
}

export interface Registration {
  email: string;
  password: string;
  full_name: string;
  phone: string;
  date_of_birth: string;
  address: Address;
  driving_licence_number?: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  role: Role;
}

export type VehicleType = "PRIVATE_CAR" | "TWO_WHEELER";
export type CoverageType = "COMPREHENSIVE" | "THIRD_PARTY_ONLY";
export type PolicyStatus = "ACTIVE" | "EXPIRED" | "CANCELLED";

export interface Vehicle {
  registration_number: string;
  vehicle_type: VehicleType;
  make: string;
  model: string;
  manufacture_year: number;
  engine_cc: number;
  ex_showroom_price: string;
}

export interface QuoteRequest {
  vehicle: Vehicle;
  coverage_type: CoverageType;
  claim_free_years: number;
  start_date?: string | null;
}

export interface Premium {
  idv: string;
  own_damage_premium: string;
  ncb_percent: number;
  ncb_discount: string;
  third_party_premium: string;
  net_premium: string;
  gst: string;
  total_premium: string;
}

export interface Quote {
  coverage_type: CoverageType;
  start_date: string;
  end_date: string;
  vehicle_age: number;
  premium: Premium;
}

export interface PolicyTerm {
  term_number: number;
  start_date: string;
  end_date: string;
  premium: Premium;
}

export interface Policy {
  id: string;
  policy_number: string;
  customer_id: string;
  status: PolicyStatus;
  coverage_type: CoverageType;
  vehicle: Vehicle;
  claim_free_years: number;
  start_date: string;
  end_date: string;
  idv: string;
  premium: Premium;
  terms: PolicyTerm[];
  cancelled_at: string | null;
  cancellation_reason: string | null;
  created_at: string;
  updated_at: string;
}

export type ClaimType =
  | "OWN_DAMAGE"
  | "THEFT"
  | "FIRE"
  | "NATURAL_CALAMITY"
  | "THIRD_PARTY"
  | "GLASS";
export type ClaimStatus = "SUBMITTED" | "IN_REVIEW" | "APPROVED" | "REJECTED" | "CLOSED";
export type FraudReviewStatus = "NOT_REQUIRED" | "PENDING" | "CLEARED" | "CONFIRMED_FRAUD";

export interface ClaimSubmission {
  policy_id: string;
  claim_type: ClaimType;
  incident_date: string;
  incident_time?: string | null;
  witness_count?: number | null;
  incident_location: string;
  description: string;
  claimed_amount: string;
  fir_number?: string | null;
}

export interface ClaimDocumentRef {
  document_id: string;
  document_type: DocumentType;
  is_valid: boolean;
  issues: string[];
}

export interface Claim {
  id: string;
  claim_number: string;
  customer_id: string;
  policy_id: string;
  policy_number: string;
  vehicle_registration_number: string;
  claim_type: ClaimType;
  incident_date: string;
  incident_time: string | null;
  witness_count: number | null;
  incident_location: string;
  description: string;
  claimed_amount: string;
  approved_amount: string | null;
  fir_number: string | null;
  status: ClaimStatus;
  /** Staff only; null for customers (BR-CLM-18). */
  fraud: {
    review_status: FraudReviewStatus;
    assessed: boolean;
    risk_score: number | null;
    risk_level: string | null;
    source: string | null;
  } | null;
  classification: { category: string; severity: string | null } | null;
  documents: ClaimDocumentRef[];
  decision_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface HistoryEntry {
  from_status: ClaimStatus | null;
  to_status: ClaimStatus;
  actor_id: string;
  actor_role: Role;
  reason: string | null;
  created_at: string;
}

export type DocumentType =
  | "FIR"
  | "VEHICLE_PHOTO"
  | "REPAIR_ESTIMATE"
  | "DRIVING_LICENCE"
  | "RC_COPY"
  | "OTHER";

export interface ClaimDocument {
  id: string;
  claim_id: string;
  customer_id: string;
  document_type: DocumentType;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  validation: {
    status: "PENDING" | "VALID" | "INVALID" | "ERROR";
    detected_type: string | null;
    issues: string[];
    confidence: number | null;
    source: string | null;
    validated_at: string | null;
  };
  duplicate_count: number;
  uploaded_at: string;
}

export interface Indicator {
  code: string;
  evidence_field: string;
  detail: string;
}

export interface Assessment {
  claim_id: string;
  version: number;
  risk_score: number;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  requires_review: boolean;
  indicators: Indicator[];
  classification: { category: string; severity: string; confidence: number };
  explanation: string;
  source: string;
  classification_source: string;
  model: string | null;
  trigger: string;
  created_at: string;
}

export interface Notification {
  id: string;
  category: string;
  title: string;
  body: string;
  reference_type: string;
  reference_id: string;
  channel: string;
  read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface Items<T> {
  items: T[];
}
