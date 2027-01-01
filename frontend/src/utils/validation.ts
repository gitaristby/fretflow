export const USERNAME_RE = /^[A-Za-z0-9_]{3,32}$/;
export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export const TITLE_MAX = 120;
export const PASSWORD_MIN = 8;

export function isValidEmail(value: string): boolean {
  return EMAIL_RE.test(value.trim());
}
