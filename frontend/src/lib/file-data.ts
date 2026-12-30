import { notFound } from "next/navigation";
import { cache } from "react";
import { loadFile } from "./api";

// One fetch per request, shared by the file layout and its pages.
export const getFile = cache(async (id: string) => {
  try {
    return await loadFile(id);
  } catch {
    notFound();
  }
});
