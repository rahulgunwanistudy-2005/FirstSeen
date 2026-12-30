"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import styles from "./FileTabs.module.css";

export function FileTabs({ id, reviewCount }: { id: string; reviewCount: number }) {
  const path = usePathname();
  const base = `/files/${id}`;
  const tabs = [
    { href: base, label: "Wire release" },
    { href: `${base}/thread`, label: "Email thread" },
    { href: `${base}/ledger`, label: "Provenance" },
    { href: `${base}/on-file`, label: "On file" },
  ];
  return (
    <nav className={styles.tabs} aria-label="File sections">
      {tabs.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          className={styles.tab}
          aria-current={path === t.href ? "page" : undefined}
        >
          {t.label}
          {t.href === base && reviewCount > 0 && (
            <span className={styles.count}>
              {reviewCount}
              <span className="visually-hidden"> waiting for review</span>
            </span>
          )}
        </Link>
      ))}
    </nav>
  );
}
