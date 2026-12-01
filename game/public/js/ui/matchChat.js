import { useEffect, useLayoutEffect, useRef, useState } from '../../vendor/hooks.module.js';
import { CHAT_MAX, chatText } from '../../../shared/matchChat.js';
import { t } from '../../../shared/i18n.js';
import { html, Icon } from './components.js';
import { net } from '../net.js';
import { useStore } from '../store.js';
import { settingsStore } from './settings.js';
import { shortcutFor } from './gameLogic/shortcuts.js';

const OBSTACLES = '.team, .gm__bonds, .gtop > *, .gm__effects, .shopbar__row, .shopbar__tools, .shopbar-tab, .chud__msg';
const GAP = 8;
const SCOPES = ['all', 'team'];
const scopeOf = (entry) => entry.scope ?? 'team';
const scopeLabel = (scope) => scope === 'all' ? t('全部') : t('我方');

function placePanel(panel, corner, hud) {
  const anchor = corner.getBoundingClientRect();
  const bounds = hud.getBoundingClientRect();
  const width = Math.min(panel.offsetWidth, bounds.width - 2 * GAP);
  const height = panel.offsetHeight;
  if (width <= 0) return false;
  const blocks = [...hud.querySelectorAll(OBSTACLES)].map((el) => el.getBoundingClientRect())
    .filter((r) => r.width > 1 && r.height > 1);
  const minX = bounds.left + GAP;
  const maxX = bounds.right - GAP - width;
  const bottom = anchor.top - GAP;
  const left = Math.max(minX, Math.min(anchor.left, maxX));
  const xs = [left, ...blocks.map((r) => r.right + GAP)].filter((x) => x >= left && x <= maxX).sort((a, b) => a - b);
  for (const x of xs) {
    let y = bottom - height;
    while (y >= bounds.top + GAP) {
      const hit = blocks.filter((r) => x < r.right + GAP && x + width + GAP > r.left && y < r.bottom + GAP && y + height + GAP > r.top);
      if (hit.length === 0) {
        panel.style.left = `${x - anchor.left}px`;
        panel.style.top = `${y - anchor.top}px`;
        return true;
      }
      y = Math.min(...hit.map((r) => r.top)) - height - GAP;
    }
  }
  return false;
}

export function MatchChat({ blocked, layout }) {
  const chat = useStore((s) => s.room?.inMatch ? s.match.chat : null);
  return chat ? html`<${Chat} key=${chat.channel} chat=${chat} blocked=${blocked} layout=${layout} />` : null;
}

function Chat({ chat, blocked, layout }) {
  const online = useStore((s) => s.connection.status === 'online');
  const myId = useStore((s) => s.me.playerId);
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState('team');
  const [drafts, setDrafts] = useState({ all: '', team: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [read, setRead] = useState({});
  const [preview, setPreview] = useState(false);
  const root = useRef(null);
  const toggle = useRef(null);
  const panel = useRef(null);
  const peek = useRef(null);
  const log = useRef(null);
  const input = useRef(null);
  const follow = useRef(true);
  const draft = drafts[scope];
  const entries = chat.entries.filter((entry) => scopeOf(entry) === scope);
  const show = open && !blocked;
  const latest = entries.at(-1)?.id ?? 0;
  const hasUnread = (key) => (chat.live[key] ?? 0) > (read[key] ?? 0);
  const lastUnread = Math.max(...SCOPES.map((key) => hasUnread(key) ? chat.live[key] : 0));
  const unread = !show && lastUnread > 0;

  const close = (restoreFocus = false) => {
    setOpen(false);
    if (restoreFocus) toggle.current?.focus({ preventScroll: true });
  };
  useEffect(() => { if (blocked) setOpen(false); }, [blocked]);
  useEffect(() => {
    if (show) {
      setRead((current) => latest > (current[scope] ?? 0) ? { ...current, [scope]: latest } : current);
      setPreview(false);
      return undefined;
    }
    if (!unread || blocked) return undefined;
    setPreview(true);
    const timer = setTimeout(() => setPreview(false), 4500);
    return () => clearTimeout(timer);
  }, [show, unread, lastUnread, latest, blocked, scope]);
  useLayoutEffect(() => {
    if (!show && !(preview && !blocked && unread)) return undefined;
    const surface = show ? panel.current : peek.current;
    const corner = root.current.closest('.gm__corner');
    const hud = corner.closest('.gm__hud');
    const position = () => {
      surface.style.visibility = placePanel(surface, corner, hud) ? 'visible' : 'hidden';
    };
    position();
    const resize = new ResizeObserver(position);
    for (const el of [hud, corner, surface, ...hud.querySelectorAll(OBSTACLES)]) resize.observe(el);
    return () => resize.disconnect();
  }, [show, preview, unread, blocked, layout]);
  useLayoutEffect(() => {
    if (!show) return;
    follow.current = true;
    input.current?.focus({ preventScroll: true });
  }, [show]);
  useLayoutEffect(() => {
    if (show && follow.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [show, latest, scope]);
  useEffect(() => {
    const onKey = (e) => {
      if (e.defaultPrevented || e.isComposing || e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key.toLowerCase() !== 'y' || blocked || show || shortcutFor(e, settingsStore.get().keys)) return;
      if (e.target?.closest?.('input, textarea, select, [contenteditable], [role="dialog"]') ||
        document.querySelector('.modal, .guide, .offerov[role="dialog"]')) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      setOpen(true);
    };
    const onPointer = (e) => { if (show && !root.current?.contains(e.target)) close(); };
    window.addEventListener('keydown', onKey, true);
    window.addEventListener('pointerdown', onPointer, true);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      window.removeEventListener('pointerdown', onPointer, true);
    };
  }, [show, blocked]);

  const submit = async (e) => {
    e.preventDefault();
    const text = chatText(draft);
    if (!text || busy || net.status !== 'online') return;
    setBusy(true);
    setError('');
    try {
      await net.request('g.chat', { channel: chat.channel, scope, text }, { timeout: 4000 });
      setDrafts((current) => current[scope] === draft ? { ...current, [scope]: '' } : current);
    } catch (err) {
      setError(err?.code === 'RATE' ? t('发送太快，请稍候') : t('消息未发送，请重试'));
    } finally {
      setBusy(false);
    }
  };
  const line = (m, withScope = false) => html`<p key=${m.id} class=${m.playerId === myId ? 'mchat__line is-mine' : 'mchat__line'}>
    ${withScope ? html`<small class="mchat__scope">${scopeLabel(scopeOf(m))}</small>` : null}
    <b>${m.name}</b> <span>${m.text}</span>
  </p>`;
  return html`<div class="mchat" ref=${root} onKeyDown=${(e) => {
    e.stopPropagation();
    if (e.key === 'Escape' && show && !e.isComposing) { e.preventDefault(); close(true); }
  }}>
    <button ref=${toggle} type="button" class=${'gm__gear mchat__toggle' + (unread ? ' is-unread' : '')}
      aria-expanded=${show} aria-controls="match-chat" aria-keyshortcuts="Y" aria-label=${t('对局聊天')}
      title=${t('对局聊天') + ' (Y)'} disabled=${blocked} onClick=${() => show ? close(true) : setOpen(true)}>
      <svg class="mchat__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2zM7 8h10M7 12h7" />
      </svg>
    </button>
    <section class="mchat__panel" id="match-chat" ref=${panel} hidden=${!show} aria-label=${t('对局聊天')}>
      <div class="mchat__head">
        <div class="mchat__channels" role="group" aria-label=${t('聊天频道')}>
          ${SCOPES.map((key) => html`<button key=${key} type="button" aria-pressed=${scope === key}
            class=${scope !== key && hasUnread(key) ? 'is-unread' : ''} onClick=${() => {
              if (key === scope) return;
              follow.current = true;
              setError('');
              setScope(key);
            }}>${scopeLabel(key)}</button>`)}
        </div>
        <button type="button" aria-label=${t('关闭')} onClick=${() => close(true)}><${Icon} name="close" /></button>
      </div>
      <div class="mchat__log" role="log" aria-label=${t('聊天记录')} tabIndex=${0} ref=${log} onScroll=${(e) => {
        const el = e.currentTarget;
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 20;
      }}>
        ${entries.length ? entries.map((m) => line(m)) : html`<p class="mchat__empty">${t('暂无消息')}</p>`}
      </div>
      ${!online || error ? html`<p class="mchat__status" role="status">${!online ? t('聊天连接已断开') : error}</p>` : null}
      <form class="mchat__form" onSubmit=${submit}>
        <input ref=${input} type="text" value=${draft} maxLength=${CHAT_MAX} autocomplete="off" enterKeyHint="send"
          aria-label=${t('聊天消息')} placeholder=${t('输入消息…')} onInput=${(e) => setDrafts({ ...drafts, [scope]: e.currentTarget.value })} />
        <button type="submit" disabled=${!online || busy || !chatText(draft)}>${t('发送')}</button>
      </form>
    </section>
    <div class="mchat__preview" ref=${peek} hidden=${show || blocked || !preview || !unread} aria-hidden="true">
      ${chat.entries.filter((m) => {
        const key = scopeOf(m);
        return m.playerId !== myId && m.id > (read[key] ?? 0) && m.id <= (chat.live[key] ?? 0);
      }).slice(-2).map((m) => line(m, true))}
    </div>
  </div>`;
}
