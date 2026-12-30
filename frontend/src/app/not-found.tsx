import Link from "next/link";

export default function NotFound() {
  return (
    <div style={{ display: "grid", gap: "0.75rem", maxWidth: "36rem" }}>
      <h1 style={{ fontFamily: "var(--serif)", fontSize: "var(--t-2xl)" }}>No file by that number</h1>
      <p>
        It may have been typed wrong, or the server has not finished starting. Pick a file from the
        list, or go back to the <Link href="/">demo files</Link>.
      </p>
    </div>
  );
}
