/** Offers a file to save. */
export function saveFile(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  // Some browsers read the file a moment later.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** A song title as a file name. */
export function fileName(title: string | undefined): string {
  return (title ?? "tab").replace(/[^a-z0-9_\- ]/gi, "_");
}
