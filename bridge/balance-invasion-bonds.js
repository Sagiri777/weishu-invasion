import { readFileSync } from 'node:fs';
import { invasionEffectParameters } from '../game/server/sim/battle/invasionBondValues.js';

import { invasionDescriptionTemplate } from './invasion-descriptions.js';
import { renderBalanceDescription } from '../game_ops/shared/balanceDescription.js';

const readData = name => JSON.parse(readFileSync(new URL('../data/' + name, import.meta.url), 'utf8'));
const { bonds } = readData('bonds.json');
export const monsterUnitRules = readData('monster_bond_effects.json');
const groups = { MAIN: '核心羁绊', MINOR: '小羁绊', SUB: '附加羁绊' };
const tierNames = ['一档', '二档'];

function tierFields(key, label, levels, format, alwaysNumber = false) {
  return levels.map((value, index) => {
    const numbered = alwaysNumber || levels.length > 1;
    return {
      key: numbered ? key + (index + 1) : key,
      label: numbered ? tierNames[index] + ' · ' + label : label,
      value, ...format,
    };
  });
}

const catalog = bonds.map(bond => {
  const id = 'mon_' + bond.id;
  const fields = tierFields('threshold', '激活所需不同怪物', bond.thresholds,
    { unit: '种', min: 1, max: 99, step: 1 }, true);
  for (const [key, { label, levels, ...format }] of Object.entries(invasionEffectParameters[id] ?? {})) {
    fields.push(...tierFields(key, label, levels, format));
  }
  if (monsterUnitRules.bonds[id]) {
    fields.push(...tierFields('extraPerUnit', '每个单位增加怪物', monsterUnitRules.bonds[id].map(row => row.extraPerUnit),
      { unit: '只', min: 0, max: 32, step: 1 }));
  }
  if (id === 'mon_minor_special') {
    fields.push(...tierFields('statMultiplier', '回合结算后的全属性倍率', monsterUnitRules.special.statMultipliers,
      { unit: '倍', min: 0.01, max: 100, step: 0.01 }));
    for (const [tier, value] of Object.entries(monsterUnitRules.special.coinsByTier)) {
      fields.push({ key: 'coins' + tier, label: tier + '阶怪物被击倒时奖励资金', value, unit: '点', min: 0, max: 100, step: 1 });
    }
  }
  return { id, name: bond.name, group: groups[bond.kind], descriptionTemplate: invasionDescriptionTemplate(id), fields };
});
const entriesByBond = new Map(catalog.map(entry => [entry.id, entry]));

// The worker can also read an externally edited file. Apply the same field bounds as the editor to numeric inputs.
export function invasionBondSetting(id, key, patch) {
  const n = patch?.[key];
  if (!Number.isFinite(n)) return undefined;
  const field = entriesByBond.get(id)?.fields.find(f => f.key === key);
  if (!field || n < field.min || n > field.max || (field.step === 1 && !Number.isInteger(n))) return undefined;
  return n;
}

export function invasionBondBalanceCatalog() {
  return catalog;
}

export function balancedInvasionBond(record, patch) {
  if (!record || !patch) return record;
  const entry = entriesByBond.get(record.bondId);
  if (!entry) return record;
  const changed = entry.fields.filter(f => invasionBondSetting(record.bondId, f.key, patch) != null && patch[f.key] !== f.value);
  const text = typeof patch.descriptionTemplate === 'string' ? patch.descriptionTemplate : null;
  if (!changed.length && !text) return record;
  const thresholds = record.thresholds.map((n, i) => invasionBondSetting(record.bondId, 'threshold' + (i + 1), patch) ?? n);
  const valid = Object.fromEntries(changed.map(field => [field.key, patch[field.key]]));
  const desc = renderBalanceDescription(entry, { ...valid, descriptionTemplate: text });
  return { ...record, activeCount: thresholds[0], thresholds, desc, descRaw: desc };
}

// Keep the wire record sparse. No editor fields or inactive tiers travel to the defender.
export function invasionEffectSnapshot(id, tier, patch) {
  if (!tier || !patch) return null;
  let values = null;
  for (const [key, { levels }] of Object.entries(invasionEffectParameters[id] ?? {})) {
    const field = levels.length > 1 ? key + tier : key;
    const n = invasionBondSetting(id, field, patch);
    if (n != null) (values ??= {})[key] = n;
  }
  return values;
}
