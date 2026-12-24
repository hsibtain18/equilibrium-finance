import { Capacitor } from '@capacitor/core';
import { Directory, Encoding, Filesystem } from '@capacitor/filesystem';
import { Share } from '@capacitor/share';

/** Hand a text file (CSV) to the user. */
export function saveTextFile(blob: Blob, filename: string): Promise<void> {
  return saveFile(blob, filename, false);
}

/** Hand a binary file (such as a ZIP) to the user. */
export function saveBinaryFile(blob: Blob, filename: string): Promise<void> {
  return saveFile(blob, filename, true);
}

/** The file plugin takes binary data as base64 text. */
function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '');
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

/**
 * Hand a file to the user. Browsers download it; the Android and iOS web views ignore
 * downloads, so the app opens the share sheet (save to Files or Drive, send by email...).
 */
async function saveFile(blob: Blob, filename: string, binary: boolean): Promise<void> {
  if (Capacitor.isNativePlatform()) {
    const { uri } = await Filesystem.writeFile({
      path: filename,
      data: binary ? await toBase64(blob) : await blob.text(),
      directory: Directory.Cache,
      // Without an encoding the data is read as base64.
      ...(binary ? {} : { encoding: Encoding.UTF8 }),
    });
    try {
      await Share.share({ title: filename, files: [uri] });
    } catch (err) {
      // Closing the share sheet without choosing anything is not a failure.
      if (!/cancel/i.test(String((err as Error)?.message))) throw err;
    }
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
