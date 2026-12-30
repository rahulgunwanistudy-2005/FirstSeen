"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { post, waitForJob } from "@/lib/api";

export function ReviewActions({ fileId, itemKey }: { fileId: string; itemKey: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");

  async function resolve(paymentContact: boolean) {
    setBusy(true);
    setText("");
    try {
      const { job_id } = await post<{ job_id: string }>(`/api/files/${fileId}/reviews`, {
        key: itemKey,
        payment_contact: paymentContact,
        by: "maya@cedarlinetitle.example",
        note: paymentContact ? "Used for payment: hold until verified." : "Not a payment contact.",
      });
      await waitForJob(job_id);
      setText(paymentContact ? "Marked as a payment contact. The wire stays held." : "Marked as not a payment contact.");
      router.refresh();
    } catch (error) {
      setText(error instanceof Error ? error.message : "Could not save the decision.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap", alignItems: "center" }}>
      <button type="button" className="btn" disabled={busy} onClick={() => resolve(true)}>
        It is a payment contact
      </button>
      <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => resolve(false)}>
        Not a payment contact
      </button>
      <span role="status">{text}</span>
    </div>
  );
}
