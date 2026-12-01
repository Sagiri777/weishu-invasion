import { randomBytes } from 'node:crypto';
import { ERR } from '../shared/constants.js';
import { CHAT_KEEP, chatText } from '../shared/matchChat.js';

// The match object owns the channel. History expires with it, including on a rematch in the same room.
const channels = new WeakMap();

export function startMatchChat(room) {
  if (!room.match || room.mode !== 'coop' || channels.has(room.match)) return null;
  channels.set(room.match, { channel: randomBytes(12).toString('hex'), all: [], team: [], last: new Map(), seq: 0 });
  return matchChatSnapshot(room);
}

export function matchChatSnapshot(room) {
  const chat = room.match && channels.get(room.match);
  return chat ? { t: 'm.chat', channel: chat.channel, entries: [...chat.all, ...chat.team].sort((a, b) => a.id - b.id) } : null;
}

export function postMatchChat(room, seat, msg, now) {
  const chat = room.match && channels.get(room.match);
  if (!chat || msg.channel !== chat.channel) return { error: ERR.WRONG_PHASE };
  const text = chatText(msg.text);
  if (!text) return { error: ERR.BAD_MSG };
  if (now - (chat.last.get(seat.playerId) ?? -Infinity) < 650) return { error: ERR.RATE };
  chat.last.set(seat.playerId, now);
  return append(chat, { playerId: seat.playerId, name: seat.name, text }, msg.scope === 'all' ? 'all' : 'team');
}

function append(chat, message, scope) {
  const entry = { id: ++chat.seq, ...message, scope };
  chat[scope].push(entry);
  if (chat[scope].length > CHAT_KEEP) chat[scope].shift();
  return { t: 'm.chat', channel: chat.channel, entry };
}

export function receivePublicMatchChat(room, { playerId, name, text }) {
  const chat = room.match && channels.get(room.match);
  return chat ? append(chat, { playerId, name, text }, 'all') : null;
}
