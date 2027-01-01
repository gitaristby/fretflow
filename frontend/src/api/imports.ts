import { send, sendForm } from "@/api/client";
import type { ImportDraft, ImportSelection, ImportedTrack } from "@/api/types";

/** MIDI import endpoints: upload, draft, cancel and confirm. */
export const importsApi = {
  /** Multipart upload of a user MIDI file; returns the private draft. */
  async upload(file: File): Promise<ImportDraft> {
    const form = new FormData();
    // The backend never uses the name as a path; it is display text only.
    form.append("file", file, file.name);
    return sendForm<ImportDraft>("/api/imports", form);
  },

  async getDraft(id: string): Promise<ImportDraft> {
    const response = await send<ImportDraft>(
      `/api/imports/${encodeURIComponent(id)}`,
    );
    return response.data;
  },

  async confirm(
    id: string,
    selection: ImportSelection,
  ): Promise<{ track: ImportedTrack; created: boolean }> {
    const { data, status } = await send<ImportedTrack>(
      `/api/imports/${encodeURIComponent(id)}/confirm`,
      { method: "POST", body: JSON.stringify(selection) },
    );
    // 200 means the same file with the same selection was already imported.
    return { track: data, created: status === 201 };
  },

  async cancel(id: string): Promise<void> {
    await send<void>(`/api/imports/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
  },
};
