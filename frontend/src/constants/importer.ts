// Upload limits of the import flow. The backend enforces the real limit while
// reading the stream and exposes it in the admin panel; this copy only saves a
// doomed upload and shows the number in the drop zone hint.
export const IMPORT_MAX_BYTES = 1024 * 1024;
export const IMPORT_MAX_MB = 1;
