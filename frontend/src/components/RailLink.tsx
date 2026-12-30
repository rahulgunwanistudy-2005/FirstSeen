"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import styles from "./Rail.module.css";

export function RailLink({
  href,
  children,
  match = "exact",
}: {
  href: string;
  children: ReactNode;
  match?: "exact" | "prefix";
}) {
  const path = usePathname();
  const active = match === "exact" ? path === href : path === href || path.startsWith(`${href}/`);
  return (
    <Link href={href} className={styles.link} aria-current={active ? "page" : undefined}>
      {children}
    </Link>
  );
}
