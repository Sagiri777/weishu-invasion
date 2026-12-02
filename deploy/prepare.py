#!/usr/bin/env python3
"""Build the Linux application directory from the pinned upstream 4v4 release."""

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

RELEASE_SHA = "6e70101d7edf8cb529ef158a705b1d83b5c713fec5b39324e90f36bb419a073e"
ASSETS_SHA = "18410a8651fdb5133d35b0e9f91e96bfd67d3a6eff2192446f3c00bd3dc7ba86"
PATCHES = {
    "server/http/websocket.js": "f02335ded2e9dfd1e7938b61f8fc0e8901ea34792e3e8f3a6b8922c1fc2d46a4",
    "package-lock.json": "95b64d3fc2ad3e859ce2d18d74addd2c1f763a60cd08dbb51a5c6fa31da333da",
}
CAMPS = {"game", "game_ops"}
SOURCE = Path(__file__).resolve().parents[1]
CHAT_SHARED = (
    "public/css/station-ui.css",
    "public/suite.js",
    "public/css/screens/match-chat.css",
    "public/js/ui/matchChat.js",
    "server/matchChat.js",
    "shared/matchChat.js",
)
CHAT_GAME = (
    "public/index.html",
    "public/js/main.js",
    "public/js/screens/lobby.js",
    "public/js/store.js",
    "public/js/screens/game.js",
    "public/js/ui/shopBar.js",
    "server/lobby.js",
    "shared/protocol.js",
    *(f"public/i18n/{lang}.json" for lang in ("en", "ja", "ko", "zh-TW")),
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected pinned release source: {old!r}")
    return text.replace(old, new)


def extract(archive, target, expected_digest, *, assets=False):
    if digest(archive) != expected_digest:
        raise ValueError(f"SHA-256 verification failed: {archive}")
    with ZipFile(archive) as package:
        written = set()
        for member in package.infolist():
            path = PurePosixPath(member.filename)
            if member.is_dir() or len(path.parts) < 2 or path.parts[0] != "4v4-Portable":
                continue
            rel = PurePosixPath(*path.parts[1:])
            root = rel.parts[0]
            if assets:
                asset_paths = {("public", "assets"), ("public", "fonts"), ("data", "local-assets.json"), ("data", "local-fx.json")}
                if root not in CAMPS or rel.parts[1:3] not in asset_paths:
                    continue
            elif root not in CAMPS | {"bridge", "data"} and str(rel) not in {"package.json", "start.js"}:
                continue
            if "node_modules" in rel.parts or rel.suffix.lower() in {".exe", ".dll", ".bat", ".ps1", ".node"}:
                continue
            if ".." in rel.parts or "\\" in str(rel) or stat.S_ISLNK(member.external_attr >> 16) or rel in written:
                raise ValueError(f"Unexpected archive entry: {member.filename}")
            out = target / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            with package.open(member) as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            written.add(rel)
        if not written:
            raise ValueError(f"No supported files in {archive}")


def apply_overlays(target):
    # The pinned release's game_ops has its own theme and protocol additions.
    for patch, extra in (("game-ops-match-chat.patch", ["--unidiff-zero"]),
                         ("game-ops-channels.patch", []), ("game-ops-suite-lobby.patch", [])):
        subprocess.run(
            ["git", "-c", "core.whitespace=cr-at-eol", "apply", "--no-index", "--ignore-space-change",
             *extra, str(SOURCE / "deploy" / patch)],
            cwd=target,
            env={**os.environ, "GIT_CEILING_DIRECTORIES": str(target.resolve().parent)},
            check=True,
        )
    shutil.copyfile(SOURCE / "bridge/camp-lobby.js", target / "bridge/camp-lobby.js")
    for camp in sorted(CAMPS):
        for rel in CHAT_SHARED + (CHAT_GAME if camp == "game" else ()):
            out = target / camp / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / "game" / rel, out)


def edit(path, changes):
    source = path.read_text(encoding="utf-8")
    result = source
    for old, new, *marker in changes:
        if (marker[0] if marker else new) not in result:
            result = replace_once(result, old, new)
    if result != source:
        path.write_text(result, encoding="utf-8")


def apply_route_options(target):
    """Apply the source simulator's route changes to both pinned camps."""
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(target.resolve().parent)}
    for camp in sorted(CAMPS):
        command = ["git", "-c", "core.whitespace=cr-at-eol", "apply", "--no-index",
                   "--ignore-space-change", f"--directory={camp}"]
        latest = "invasion-route-checkpoints.patch"
        # The last patch edits lines introduced by the older patches, so their reverse checks no longer match.
        if subprocess.run([*command, "--reverse", "--check", str(SOURCE / "deploy" / latest)],
                          cwd=target, env=env, capture_output=True).returncode == 0:
            continue
        for name in ("invasion-route-options.patch", "invasion-route-patrol.patch", "invasion-route-ground-tiles.patch", latest):
            patch = str(SOURCE / "deploy" / name)
            if subprocess.run([*command, "--reverse", "--check", patch], cwd=target, env=env,
                              capture_output=True).returncode != 0:
                subprocess.run([*command, patch], cwd=target, env=env, check=True)


def apply_network_update(target):
    rel = "public/js/net.js"
    for camp in sorted(CAMPS):
        shutil.copyfile(SOURCE / "game" / rel, target / camp / rel)


def apply_http_update(target):
    rel = "server/http/assetViews.js"
    supported = {
        "cf8aefb34528e7ea55e84ec60b58b1f582b10b5f76d664bda36f70ca028ad1b3",  # pinned release
        "909f6f355426aaeedc02be51b0ad0bfb6247aa2f424f62517d06aa8c17409ae2",  # previous update (LF)
        "493340f5f36a3c611af65685bf5c37c03eaa425530a6b1d598aec14dc72779d5",  # previous update (CRLF)
    }
    source = SOURCE / "game" / rel
    installed = digest(source)
    pending = []
    for camp in sorted(CAMPS):
        out = target / camp / rel
        current = digest(out)
        if current == installed:
            continue
        if current not in supported:
            raise ValueError(f"Unexpected release file: {out}")
        pending.append(out)
    for out in pending:
        shutil.copyfile(source, out)


def apply_room_rules(target):
    """Install the suite-only option in both pinned engines and their bridge."""
    shutil.copyfile(SOURCE / "deploy/invasion-room-rules.js", target / "bridge/invasion-room-rules.js")
    edit(target / "bridge/camp-lobby.js", [
        ("rooms: {}, hostCamp: camp", "rooms: {}, hostCamp: camp, suiteRules: room.suiteRules"),
    ])
    edit(target / "bridge/soloOpponent.js", [
        ("version: owner.version || undefined,", "version: owner.version || undefined,\n      suiteRules: owner.opts.suiteRules,"),
    ])
    for camp in CAMPS:
        root = target / camp
        edit(root / "shared/protocol.js", [
            ("'room.setAiTakeover': { on: isBool },",
             "'room.setAiTakeover': { on: isBool },\n  'room.setSuiteRule': { rule: isId, on: isBool },"),
        ])
        edit(root / "server/lobby.js", [
            ("import { matchChatSnapshot",
             "import { changeInvasionRule, selectedRules } from '../../bridge/invasion-room-rules.js';\nimport { matchChatSnapshot",
             "import { changeInvasionRule, selectedRules } from '../../bridge/invasion-room-rules.js';"),
            ("t: 'room.state',\n", "t: 'room.state',\n      ...(selectedRules(this) ? { suiteRules: selectedRules(this) } : {}),\n"),
            ("case 'room.setAiTakeover':", "case 'room.setSuiteRule': return changeInvasionRule(this, this.roomOf(session), session, msg.rule, msg.on, ERR);\n      case 'room.setAiTakeover':"),
            ("const room = new Room(code, mode, difficulty, this.now(), version);",
             "const room = new Room(code, mode, difficulty, this.now(), version);\n    if (this.suiteRulesEnabled) room.suiteRules = [];",
             "if (this.suiteRulesEnabled) room.suiteRules = [];"),
            ("...(duel ? { duel } : {}),", "...(duel ? { duel } : {}),\n        ...(selectedRules(room)?.length ? { suiteRules: selectedRules(room) } : {}),"),
        ])
        edit(root / "server/match/host/proxy.js", [
            ("if (opts.duel) out.duel = opts.duel;", "if (opts.duel) out.duel = opts.duel;\n  if (opts.suiteRules?.length) out.suiteRules = opts.suiteRules;"),
        ])
        edit(root / "server/match/Match.js", [
            ("import { SharedPool,", "import { invasionRuleData } from '../../../bridge/invasion-room-rules.js';\nimport { SharedPool,",
             "import { invasionRuleData } from '../../../bridge/invasion-room-rules.js';"),
            ("this.data = opts.data && typeof opts.data === 'object' ? opts.data : {};",
             "this.data = invasionRuleData(opts.data && typeof opts.data === 'object' ? opts.data : {}, opts.suiteRules);"),
        ])
        edit(root / "server/match/gamedata.js", [
            ("enemy(key) { return own(this.raw.enemies, key); }",
             "enemy(key) { return this.config.suiteRemovedEnemies?.includes(key) ? null : own(this.raw.enemies, key); }"),
        ])
        waves = root / "server/match/waves.js"
        edit(waves, [
            ("const key0 = s.key ?? s.enemyKey;", "const key0 = s.key ?? s.enemyKey;\n    if (removedEnemy(gd, key0)) continue;"),
            ("if (!gd.enemy(c.enemyKey)) continue;", "if (!gd.enemy(c.enemyKey) || removedEnemy(gd, c.enemyKey)) continue;"),
        ])
        edit(waves, [
            ("export function classOf(gd, enemyKey)", "import { removedEnemy } from '../../../bridge/invasion-room-rules.js';\n\nexport function classOf(gd, enemyKey)"),
        ])
        if camp == "game_ops":
            edit(root / "server/lobby.js", [
                ("import { changeInvasionRule, selectedRules }",
                 "import { operatorRulePatch } from '../../bridge/invasion-room-rules.js';\n"
                 "import { changeInvasionRule, selectedRules }"),
                ("    if (this.suiteRulesEnabled) room.suiteRules = [];",
                 "    if (this.suiteRulesEnabled) room.suiteRules = [];\n"
                 "    room.suitePatch = () => room.modded ? undefined : operatorRulePatch(this.dataFor(room), selectedRules(room));"),
                ("    room.modeId = source.modeId;",
                 "    room.modeId = source.modeId;\n"
                 "    room.suitePatch = () => room.modded ? undefined : operatorRulePatch(this.dataFor(room), selectedRules(room));"),
            ])
            edit(root / "server/match/Match.js", [
                ("import { invasionRuleData }",
                 "import { applyOperatorPatch, operatorRulePatch } from '../../../bridge/invasion-room-rules.js';\n"
                 "import { invasionRuleData }"),
                ("    if (this.data.config?.version && !Object.hasOwn(this.data.config.modes || {}, this.modeId)) {",
                 "    this.suitePatch = opts.kitted ? undefined : operatorRulePatch(this.data, opts.suiteRules);\n"
                 "    this.data = applyOperatorPatch(this.data, this.suitePatch);\n"
                 "    if (this.data.config?.version && !Object.hasOwn(this.data.config.modes || {}, this.modeId)) {"),
                ("    this.simPool = opts.simPool || null;", "    this.simPool = this.suitePatch ? null : opts.simPool || null;"),
            ])
            edit(root / "server/match/effectsMeta.js", [
                ("import { commandMetaHandler, openSkillChangeDraft }",
                 "import { bandMetaHandler } from '../sim/content/bands/meta.js';\n"
                 "import { commandMetaHandler, openSkillChangeDraft }"),
                ("        const h = commandMetaHandler(ps) ?? reg.get(key) ?? reg.get(`band:${this.m.gd.band(ps.bandId)?.effectRef}`);",
                 "        const custom = this.m.suitePatch?.bands?.[ps.bandId];\n"
                 "        const h = commandMetaHandler(ps) ?? (custom ? bandMetaHandler(ps.bandId, custom)\n"
                 "          : reg.get(key) ?? reg.get(`band:${this.m.gd.band(ps.bandId)?.effectRef}`));"),
            ])
            edit(root / "server/match/pool.js", [
                ("return bond && ((gd.allianceCoreDraw && bond.isCore) || Number(bond.weight) > 0)",
                 "return bond && !bond.suiteRestored && ((gd.allianceCoreDraw && bond.isCore) || Number(bond.weight) > 0)"),
            ])
            edit(root / "server/sim/content/bands/meta.js", [
                ("K.band_cost_coin_reach_cnt_gain_chess_from_pool = (ps) => ({",
                 "K.suite_equip_buy_discount = ([p]) => ({\n"
                 "  onPrice(ctx, ev) {\n"
                 "    if (ev.kind === 'item') ctx.modifyPrice(-p.count);\n"
                 "  },\n"
                 "});\n\n"
                 "K.band_cost_coin_reach_cnt_gain_chess_from_pool = (ps) => ({"),
            ])
            edit(waves, [
                ("const spawns = j.spawns.map((s, i) => {", "const spawns = j.spawns.filter(s => s && !removedEnemy(gd, s.enemyKey)).map((s, i) => {"),
            ])


def apply_frontend_performance(target):
    """Keep the pinned camp clients in step with the Alliance renderer and boot."""
    patch = str(SOURCE / "deploy" / "invasion-render-budget.patch")
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(target.resolve().parent)}
    for camp in sorted(CAMPS):
        root = target / camp / "public/js"
        entry = root / "main.js"
        source = entry.read_text(encoding="utf-8")
        font_start = "\nasync function waitForFonts(ms) {"
        if font_start in source:
            start = source.index(font_start)
            end = source.index("\nfunction installGlobalErrorHandlers()", start)
            source = source[:start] + source[end:]
            source = replace_once(source, "while fonts load.", "while boot sets up the UI.")
            source = replace_once(source, "await Promise.all([waitForFonts(1200), connectWhenReady, langReady]);",
                                  "await Promise.all([connectWhenReady, langReady]);")
            entry.write_text(source, encoding="utf-8")
        edit(root / "render/app.js", [
            ("  function updateBackdrop(t) {\n    const { height } = size();",
             "  function updateBackdrop(t) {\n    if (!backdrop.visible) return;\n    const { height } = vp;"),
            ("let vp = { width: s0.width, height: s0.height };   // viewport (CSS px) of this frame: unit culling",
             "const vp = { ...s0 };   // viewport (CSS px) for unit culling, updated by resize()"),
            ("    vp.width = Math.max(1, host.clientWidth || 1); vp.height = Math.max(1, host.clientHeight || 1);\n"
             "    clock += dt;\n"
             "    if ((globalThis.devicePixelRatio || 1) !== lastDpr) { lastDpr = globalThis.devicePixelRatio || 1; resize(); }",
             "    clock += dt;\n"
             "    if ((globalThis.devicePixelRatio || 1) !== lastDpr) { lastDpr = globalThis.devicePixelRatio || 1; resize(); }\n"
             "    else if (!ro) {\n"
             "      const sz = size();\n"
             "      if (sz.width !== vp.width || sz.height !== vp.height) resize();\n"
             "    }"),
            ("  function resize() {\n    if (destroyed) return;\n    const sz = size();",
             "  function resize() {\n    if (destroyed) return;\n    const sz = size();\n"
             "    vp.width = sz.width;\n    vp.height = sz.height;"),
        ])
        command = ["git", "-c", "core.whitespace=cr-at-eol", "apply", "--no-index",
                   "--ignore-space-change", f"--directory={camp}"]
        if subprocess.run([*command, "--reverse", "--check", patch], cwd=target, env=env,
                          capture_output=True).returncode != 0:
            subprocess.run([*command, patch], cwd=target, env=env, check=True)
        rel = "render/app/frameBudget.js"
        shutil.copyfile(SOURCE / "game/public/js" / rel, root / rel)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, nargs="?")
    parser.add_argument("target", type=Path, nargs="?")
    parser.add_argument("--assets-only", action="store_true")
    refresh = parser.add_mutually_exclusive_group()
    refresh.add_argument("--refresh-room-rules", metavar="TARGET", type=Path)
    refresh.add_argument("--refresh-frontend", metavar="TARGET", type=Path)
    refresh.add_argument("--refresh-network", metavar="TARGET", type=Path)
    refresh.add_argument("--refresh-route-options", metavar="TARGET", type=Path)
    refresh.add_argument("--refresh-http", metavar="TARGET", type=Path)
    args = parser.parse_args()
    if args.refresh_room_rules:
        if args.release or args.target or args.assets_only:
            parser.error("--refresh-room-rules is used on its own")
        apply_room_rules(args.refresh_room_rules)
        return
    if args.refresh_frontend:
        if args.release or args.target or args.assets_only:
            parser.error("--refresh-frontend is used on its own")
        apply_frontend_performance(args.refresh_frontend)
        return
    if args.refresh_network:
        if args.release or args.target or args.assets_only:
            parser.error("--refresh-network is used on its own")
        apply_network_update(args.refresh_network)
        return
    if args.refresh_route_options:
        if args.release or args.target or args.assets_only:
            parser.error("--refresh-route-options is used on its own")
        apply_route_options(args.refresh_route_options)
        return
    if args.refresh_http:
        if args.release or args.target or args.assets_only:
            parser.error("--refresh-http is used on its own")
        apply_http_update(args.refresh_http)
        return
    if not args.release or not args.target:
        parser.error("release and target are required for a clean install")
    args.target.mkdir()
    if args.assets_only:
        extract(args.release, args.target, ASSETS_SHA, assets=True)
        return
    extract(args.release, args.target, RELEASE_SHA)
    apply_overlays(args.target)
    apply_room_rules(args.target)
    apply_frontend_performance(args.target)
    apply_route_options(args.target)
    apply_network_update(args.target)
    apply_http_update(args.target)
    for camp in sorted(CAMPS):
        for rel, expected in PATCHES.items():
            target = args.target / camp / rel
            if digest(target) != expected:
                raise ValueError(f"Unexpected release file: {target}")
            shutil.copyfile(SOURCE / "game" / rel, target)
        vendor = args.target / camp / "tools" / "vendor.mjs"
        vendor.parent.mkdir(exist_ok=True)
        shutil.copyfile(SOURCE / "game/tools/vendor.mjs", vendor)
        match = args.target / camp / "server/match/Match.js"
        source = match.read_text(encoding="utf-8")
        # The pinned launcher always uses authoritative battles; keep that decision within Invasion.
        source = replace_once(source, " : envClientCombat());", " : false);")
        source = replace_once(source, "const envClientCombat = () => String(env('SP_COMBAT') || '').toLowerCase() !== 'server';\n", "")
        match.write_text(source, encoding="utf-8")
    entry = args.target / "start.js"
    text = entry.read_text(encoding="utf-8")
    text = replace_once(text, "await fn({ ...options, port, camp:", "await fn({ ...options, studio: false, port, camp:")
    text = replace_once(text, "const servers = [];", "export const servers = [];")
    text = replace_once(text, "// Live spectators consume the authoritative server snapshots.\nprocess.env.SP_COMBAT = 'server';\n", "")
    text = replace_once(text, "process.on('SIGINT', () => shutdown('SIGINT'));\nprocess.on('SIGTERM', () => shutdown('SIGTERM'));",
                        "if (!process.env.SP_SUITE_ACTIVE) {\n  process.on('SIGINT', () => shutdown('SIGINT'));\n  process.on('SIGTERM', () => shutdown('SIGTERM'));\n}")
    entry.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
