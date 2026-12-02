// Built-in room rules for the two Invasion backends, copied into bridge/ by prepare.py.
// The combined launcher enables the shared rules for this process and its match workers.
const alliance = process.env.SP_SUITE_ALLIANCE_RULES ? await import(process.env.SP_SUITE_ALLIANCE_RULES) : null;

const enemies = {
  'remove-visitor': 'enemy_1389_winbab_2',
  'remove-bombardier': 'enemy_1361_dthrow',
};

export function selectedRules(room) {
  return room.campGroup?.suiteRules ?? room.suiteRules;
}

export function changeInvasionRule(lobby, room, session, rule, on, errors) {
  if (!room) return { error: errors.NOT_IN_ROOM };
  const group = room.campGroup;
  if (room.hostId !== session.playerId || (group && group.rooms[group.hostCamp] !== room)) return { error: errors.NOT_HOST };
  const rooms = group ? Object.values(group.rooms) : [room];
  if (group?.duel || rooms.some(r => r.match)) return { error: errors.ROOM_STARTED };
  if (rooms.some(r => r.versionVote)) return { error: errors.VERSION_VOTE };
  const owner = group ?? room;
  const current = selectedRules(room);
  const strategy = alliance?.SUITE_STRATEGY_RULES.includes(rule) && !rooms.some(r => r.modded);
  if (!current || (!Object.hasOwn(enemies, rule) && !strategy)) return { error: errors.BAD_TARGET };
  if (current.includes(rule) === on) return { ok: true };
  owner.suiteRules = on ? [...current, rule] : current.filter(id => id !== rule);
  lobby.dropReplay(room, session.playerId);
  for (const projection of rooms) {
    for (const seat of projection.seats) if (seat && !seat.isBot && seat.playerId !== session.playerId) seat.ready = false;
  }
  lobby.broadcastState(room);
  return { ok: true };
}

export function invasionRuleData(data, selected) {
  if (!selected?.length) return data;
  const keys = selected.map(id => enemies[id]).filter(Boolean);
  if (!keys.length) return data;
  const out = { ...data, config: { ...data.config, suiteRemovedEnemies: keys } };
  if (data.config?.monsterOnly) {
    out.chess = Object.fromEntries(Object.entries(data.chess || {}).filter(([id]) =>
      !keys.some(key => id === `chess_mon_${key}` || id === `chess_mon_${key}_b`)));
  }
  return out;
}

export function operatorRulePatch(data, selected) {
  const rules = selected?.filter(id => alliance?.SUITE_STRATEGY_RULES.includes(id));
  return rules?.length ? alliance.suiteRulePatch(data, rules) : undefined;
}

export function applyOperatorPatch(data, patch) {
  return patch ? alliance.applySuitePatch(data, patch) : data;
}

export function removedEnemy(gd, key) {
  return gd?.config?.suiteRemovedEnemies?.includes(key) === true;
}
