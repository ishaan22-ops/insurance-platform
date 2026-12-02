import { request, requestBlob } from "./client";
import type {
  Assessment,
  Claim,
  ClaimDocument,
  ClaimStatus,
  ClaimSubmission,
  Customer,
  DocumentType,
  HistoryEntry,
  Items,
  Notification,
  Policy,
  PolicyStatus,
  Quote,
  QuoteRequest,
  Registration,
  TokenResponse,
} from "./types";

const v1 = "/api/v1";
const qs = (params: Record<string, string | number | boolean | undefined | null>) => {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return entries.length ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))}` : "";
};

export const api = {
  // customer-service
  register: (body: Registration) => request<Customer>("POST", `${v1}/customers/register`, { json: body }),
  login: (email: string, password: string) =>
    request<TokenResponse>("POST", `${v1}/auth/login`, { json: { email, password } }),
  me: () => request<Customer>("GET", `${v1}/customers/me`),
  updateMe: (changes: Partial<Pick<Customer, "full_name" | "phone" | "address" | "driving_licence_number">>) =>
    request<Customer>("PATCH", `${v1}/customers/me`, { json: changes }),

  // policy-service
  quote: (body: QuoteRequest) => request<Quote>("POST", `${v1}/policies/quote`, { json: body }),
  buyPolicy: (body: QuoteRequest) => request<Policy>("POST", `${v1}/policies`, { json: body }),
  policies: (status?: PolicyStatus) =>
    request<Items<Policy>>("GET", `${v1}/policies${qs({ status })}`).then((r) => r.items),
  policy: (id: string) => request<Policy>("GET", `${v1}/policies/${encodeURIComponent(id)}`),
  cancelPolicy: (id: string, reason: string) =>
    request<Policy>("POST", `${v1}/policies/${encodeURIComponent(id)}/cancel`, { json: { reason } }),
  renewPolicy: (id: string) => request<Policy>("POST", `${v1}/policies/${encodeURIComponent(id)}/renew`),

  // claim-service
  submitClaim: (body: ClaimSubmission) => request<Claim>("POST", `${v1}/claims`, { json: body }),
  claims: (status?: ClaimStatus) =>
    request<Items<Claim>>("GET", `${v1}/claims${qs({ status })}`).then((r) => r.items),
  claim: (id: string) => request<Claim>("GET", `${v1}/claims/${encodeURIComponent(id)}`),
  claimHistory: (id: string) =>
    request<Items<HistoryEntry>>("GET", `${v1}/claims/${encodeURIComponent(id)}/history`).then((r) => r.items),
  transition: (id: string, to_status: ClaimStatus, reason?: string, approved_amount?: string) =>
    request<Claim>("POST", `${v1}/claims/${encodeURIComponent(id)}/transition`, {
      json: { to_status, reason: reason || null, approved_amount: approved_amount || null },
    }),
  fraudReview: (id: string, outcome: "CLEARED" | "CONFIRMED_FRAUD", notes: string) =>
    request<Claim>("POST", `${v1}/claims/${encodeURIComponent(id)}/fraud-review`, { json: { outcome, notes } }),

  // document-service
  documents: (claimId: string) =>
    request<Items<ClaimDocument>>("GET", `${v1}/claims/${encodeURIComponent(claimId)}/documents`).then((r) => r.items),
  uploadDocument: (claimId: string, documentType: DocumentType, file: File) => {
    const form = new FormData();
    form.append("document_type", documentType);
    form.append("file", file);
    return request<ClaimDocument>("POST", `${v1}/claims/${encodeURIComponent(claimId)}/documents`, { form });
  },
  documentContent: (id: string) => requestBlob(`${v1}/documents/${encodeURIComponent(id)}/content`),
  revalidate: (id: string) => request<ClaimDocument>("POST", `${v1}/documents/${encodeURIComponent(id)}/revalidate`),

  // fraud-service (staff)
  assessments: (claimId: string) =>
    request<{ latest: Assessment; history: Assessment[] }>(
      "GET", `${v1}/fraud/assessments/${encodeURIComponent(claimId)}`),
  reassess: (claimId: string) => request<Assessment>("POST", `${v1}/fraud/assess`, { json: { claim_id: claimId } }),

  // notification-service
  notifications: (unreadOnly = false) =>
    request<{ items: Notification[]; unread_count: number }>(
      "GET", `${v1}/notifications${qs({ unread_only: unreadOnly || undefined, limit: 100 })}`),
  markRead: (id: string) => request<Notification>("POST", `${v1}/notifications/${encodeURIComponent(id)}/read`),
};
