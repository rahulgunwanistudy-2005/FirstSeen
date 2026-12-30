import { FileTabs } from "@/components/FileTabs";
import { SavedCopyNotice } from "@/components/SavedCopyNotice";
import { StatusMark } from "@/components/StatusMark";
import { day } from "@/lib/format";
import { getFile } from "@/lib/file-data";
import styles from "./file.module.css";

export default async function FileLayout({ children, params }: LayoutProps<"/files/[id]">) {
  const { id } = await params;
  const { data, live } = await getFile(id);
  const { file, analysis } = data;
  const [street, ...rest] = file.property_address.split(",");
  return (
    <article className={styles.file} aria-labelledby="file-title">
      {!live && <SavedCopyNotice />}
      <header className={styles.header}>
        <div>
          <h1 id="file-title" className={styles.title}>
            {street}
            {rest.length > 0 && <span className={styles.city}>{rest.join(",").trim()}</span>}
          </h1>
          <p className={styles.sub}>
            File <span className="num">{file.file_id}</span>, opened {day(file.opened_at)} by{" "}
            {file.officer}
          </p>
        </div>
        {analysis && <StatusMark status={analysis.verdict.status} />}
      </header>
      <FileTabs id={file.file_id} reviewCount={analysis?.review_items.length ?? 0} />
      <div className={styles.body}>{children}</div>
    </article>
  );
}
