export const CHAT_MAX = 180;
export const CHAT_KEEP = 40;

// Each scope retains its own history. Entries without a scope came from a team-only server.
export function appendChatEntry(entries, entry) {
  const scope = entry.scope ?? 'team';
  const matching = entries.filter((item) => (item.scope ?? 'team') === scope);
  const oldest = matching.length >= CHAT_KEEP ? matching[0] : null;
  return [...entries.filter((item) => item !== oldest), entry];
}

export function chatText(value) {
  if (typeof value !== 'string' || value.length > CHAT_MAX) return '';
  return value.replace(/[\p{Cc}\u202a-\u202e\u2066-\u2069]/gu, ' ').trim();
}
