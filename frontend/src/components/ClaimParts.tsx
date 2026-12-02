import { useState, type FormEvent } from "react";

import { api } from "../api/endpoints";
import type { ClaimDocument, DocumentType, HistoryEntry } from "../api/types";
import { dateTime, fileSize, label } from "../format";
import { useAction } from "../hooks";
import { Empty, ErrorBanner, Field, StatusBadge } from "./ui";

/** `staff` changes the actor wording: customers read "by you", adjusters "by customer". */
export function Timeline({ entries, staff = false }: { entries: HistoryEntry[]; staff?: boolean }) {
  const actor = (h: HistoryEntry) =>
    h.actor_role === "CUSTOMER" ? (staff ? "customer" : "you") : label(h.actor_role).toLowerCase();
  return (
    <ol className="timeline">
      {entries.map((h, i) => (
        <li key={i}>
          <div className="spread">
            <strong>{h.from_status ? `${label(h.from_status)} → ${label(h.to_status)}` : "Claim submitted"}</strong>
            <span className="small muted">{dateTime(h.created_at)}</span>
          </div>
          <div className="small muted">by {actor(h)}</div>
          {h.reason && <div className="small">“{h.reason}”</div>}
        </li>
      ))}
    </ol>
  );
}

const DOC_TYPES: DocumentType[] = ["FIR", "VEHICLE_PHOTO", "REPAIR_ESTIMATE", "DRIVING_LICENCE", "RC_COPY", "OTHER"];
const ISSUE_TEXT: Record<string, string> = {
  TYPE_MISMATCH: "This doesn't look like the document type you selected.",
  UNREADABLE: "We couldn't read the document.",
  EXPIRED: "The document had expired on the incident date.",
  MISSING_FIELDS: "Required details are missing.",
  NAME_MISMATCH: "The name on the document doesn't match yours.",
  VEHICLE_MISMATCH: "The document refers to a different vehicle.",
  DATE_INCONSISTENT: "The document's date conflicts with the incident date.",
  SUSPECTED_TAMPERING: "The document appears to have been edited.",
};

async function download(doc: ClaimDocument) {
  const blob = await api.documentContent(doc.id);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = doc.original_filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function DocumentList({ documents, staff, onChange }: {
  documents: ClaimDocument[];
  staff?: boolean;
  onChange?: () => void;
}) {
  const revalidate = useAction(api.revalidate);
  if (!documents.length) return <Empty title="No documents yet" />;
  return (
    <>
      <ErrorBanner error={revalidate.error} />
      <div className="table-wrap">
        <table>
          <thead><tr><th>Document</th><th>Type</th><th>Check</th><th /></tr></thead>
          <tbody>
            {documents.map((d) => (
              <tr key={d.id}>
                <td>
                  {d.original_filename}
                  <div className="small muted">{fileSize(d.size_bytes)} · {dateTime(d.uploaded_at)}</div>
                  {staff && d.duplicate_count > 0 && (
                    <div className="small" style={{ color: "var(--danger)" }}>
                      Same file is attached to {d.duplicate_count} other claim{d.duplicate_count > 1 ? "s" : ""}
                    </div>
                  )}
                </td>
                <td>{label(d.document_type)}</td>
                <td>
                  <StatusBadge value={d.validation.status}
                               text={d.validation.status === "PENDING" ? "Checking…" : undefined} />
                  {d.validation.issues.map((i) => (
                    <div key={i} className="small" style={{ color: "var(--danger)" }}>{ISSUE_TEXT[i] ?? label(i)}</div>
                  ))}
                  {staff && d.validation.source && (
                    <div className="small muted">
                      {d.validation.detected_type && `detected ${label(d.validation.detected_type)} · `}
                      {d.validation.source}
                    </div>
                  )}
                </td>
                <td className="num">
                  <div className="row" style={{ justifyContent: "flex-end" }}>
                    <button className="btn link" onClick={() => void download(d)}>Download</button>
                    {staff && (
                      <button className="btn link" disabled={revalidate.busy}
                              onClick={async () => { if (await revalidate.run(d.id)) onChange?.(); }}>
                        Re-check
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function UploadDocument({ claimId, onUploaded, firNeeded }: {
  claimId: string;
  onUploaded: () => void;
  firNeeded: boolean;
}) {
  const [type, setType] = useState<DocumentType>(firNeeded ? "FIR" : "VEHICLE_PHOTO");
  const [file, setFile] = useState<File | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const upload = useAction(api.uploadDocument);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    if (await upload.run(claimId, type, file)) {
      setFile(null);
      setInputKey((k) => k + 1);
      onUploaded();
    }
  }

  return (
    <form onSubmit={submit} className="stack">
      <ErrorBanner error={upload.error} />
      <div className="fields">
        <Field label="Document type" name="document_type">
          <select id="document_type" value={type} onChange={(e) => setType(e.target.value as DocumentType)}>
            {DOC_TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}
          </select>
        </Field>
        <Field label="File" name="file" hint="PDF, JPEG or PNG, up to 10 MB">
          <input key={inputKey} id="file" type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
                 onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </Field>
      </div>
      <div>
        <button className="btn primary" disabled={!file || upload.busy}>{upload.busy ? "Uploading…" : "Upload"}</button>
      </div>
    </form>
  );
}
