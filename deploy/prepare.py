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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--assets-only", action="store_true")
    args = parser.parse_args()
    args.target.mkdir()
    if args.assets_only:
        extract(args.release, args.target, ASSETS_SHA, assets=True)
        return
    extract(args.release, args.target, RELEASE_SHA)
    apply_overlays(args.target)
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
