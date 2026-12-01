export const CHAT_MAX = 180;
export const CHAT_KEEP = 40;

export function chatText(value) {
  if (typeof value !== 'string' || value.length > CHAT_MAX) return '';
  return value.replace(/[\p{Cc}\u202a-\u202e\u2066-\u2069]/gu, ' ').trim();
}
