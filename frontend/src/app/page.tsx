import Link from "next/link";
import { SavedCopyNotice } from "@/components/SavedCopyNotice";
import { StatusMark } from "@/components/StatusMark";
import { loadEval, loadFiles } from "@/lib/api";
import styles from "./home.module.css";

const WHAT: Record<string, string> = {
  "26-0418": "Seller's real email account is hijacked: DKIM passes, new account, new callback number.",
  "26-0422": "Look-alike of the title company's domain sends a PDF with new payoff details.",
  "26-0431": "The change exists only inside a scanned wire letter.",
  "26-0435": "Seller really changed banks; the officer verified it by calling the number on file.",
  "26-0440": "An ordinary closing. Numbers are restated in different formats.",
  "26-0447": "One digit changed in the seller's account, from a look-alike domain.",
  "26-0452": "A new number the model cannot place with confidence; a person decides.",
};

export default async function Home() {
  const [{ data: files, live }, evaluation] = await Promise.all([
    loadFiles().catch(() => ({ data: [], live: false })),
    loadEval().catch(() => null),
  ]);
  const fs = evaluation?.data.readers.firstseen;
  return (
    <div className={styles.page}>
      {!live && <SavedCopyNotice />}
      <section className={styles.intro} aria-labelledby="intro-title">
        <h1 id="intro-title" className={styles.title}>
          Never call the number the fraudster gave you.
        </h1>
        <p className={styles.lede}>
          Two days before closing, an email says the seller&apos;s bank details changed and gives a
          number to call to confirm. FirstSeen traces every phone number, account and routing
          number in the thread back to where it first appeared, and holds the wire when a payment
          contact is new to the file. ALTA&apos;s guidance is to verify at a number obtained
          independently, because the fraudster answers the one in the email.
        </p>
        <div className={styles.actions}>
          <Link className="btn" href="/files/26-0418">
            Open the 1418 Alder Ct file
          </Link>
          <Link className="btn btn-quiet" href="/evaluation">
            See how well it works
          </Link>
        </div>
        {fs && (
          <p className={styles.proof}>
            On {evaluation.data.corpus.threads} synthetic closing threads: {fs.caught.k} of {fs.caught.n} fraud
            threads held, {fs.wrongly_blocked.k} of {fs.wrongly_blocked.n} legitimate threads held by
            mistake.
          </p>
        )}
      </section>

      <section aria-labelledby="files-title">
        <h2 id="files-title" className={styles.h2}>
          Demo files
        </h2>
        <p className={styles.note}>
          Every name, firm, bank and number here is fictional. Nothing to sign in to.
        </p>
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">Property</th>
              <th scope="col">What happens in the thread</th>
              <th scope="col">Wire</th>
            </tr>
          </thead>
          <tbody>
            {files.map((f) => (
              <tr key={f.file_id}>
                <th scope="row">
                  <Link href={`/files/${f.file_id}`}>{f.property_address.split(",")[0]}</Link>
                  <span className={`${styles.fileNo} num`}>{f.file_id}</span>
                </th>
                <td>{WHAT[f.file_id] ?? "Your own file."}</td>
                <td>{f.status ? <StatusMark status={f.status} /> : "Not read yet"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
