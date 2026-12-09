/**
 * Saves text as a file. The link goes into the document before the click (some browsers ignore a click on a
 * detached link) and the object URL is revoked a moment later, once the download has started, not synchronously.
 */
export function saveText(text: string, filename: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.hidden = true;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Saves bytes (a ZIP archive) as a file, the same way as saveText. */
export function saveBytes(bytes: Uint8Array<ArrayBuffer>, filename: string, type = "application/zip") {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.hidden = true;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
