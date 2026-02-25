#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
img_migrate.py
- Convertit les images trouvées dans public/** et src/assets/** vers webp ou avif
- Met à jour les références dans le code (tsx, ts, jsx, js, css, mdx, json)
- Cross-platform, dry-run, backup, report, exclusions usuelles monorepo
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

IGNORED_DIR_NAMES = {
    "node_modules", ".next", "dist", "build", ".turbo", "coverage", "storybook-static",
    ".git", ".hg", ".svn", ".idea", ".vscode", ".cache", ".vercel", ".output",
}

SOURCE_EXTS = {".png", ".jpg", ".jpeg"}  # + d'autres possibles, on ignore gif/svg/ico explicitement
SKIP_EXTS = {".gif", ".svg", ".ico"}     # règles CDC

CODE_EXTS = {".tsx", ".ts", ".jsx", ".js", ".css", ".mdx", ".json"}

# Match "something.png" / 'something.jpg' / (something.jpeg) dans des strings
# Capture l'extension, tolère query/hash, évite http(s)://
ASSET_REF_RE = re.compile(
    r"""
    (?P<prefix>["'`(])                       # début (string ou url( ... )
    (?P<path>(?!https?:\/\/)[^"'`()\s]+?)    # chemin (pas d'URL externe)
    (?P<ext>\.(?:png|jpe?g))                 # extension source
    (?P<suffix>(?:[?#][^"'`()\s]*)?)         # query/hash optionnel
    (?P<closer>["'`)])                       # fin
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Match url(...) CSS (avec ou sans quotes)
CSS_URL_RE = re.compile(
    r"""
    url\(\s*
    (?P<q>["']?)                             # quote optionnelle
    (?P<path>(?!https?:\/\/)[^)'" \t\r\n]+?) # pas d'URL externe
    (?P<ext>\.(?:png|jpe?g))
    (?P<suffix>(?:[?#][^)'" \t\r\n]*)?)
    (?P=q)
    \s*\)
    """,
    re.IGNORECASE | re.VERBOSE,
)

@dataclass
class ConvertItem:
    src: str
    dst: str
    action: str              # "converted" | "skipped_exists" | "skipped_unsupported" | "error"
    error: Optional[str] = None
    sha1_before: Optional[str] = None
    sha1_after: Optional[str] = None

@dataclass
class PatchItem:
    file: str
    changed: bool
    replacements: int
    error: Optional[str] = None

def sha1_file(p: Path) -> str:
    h = hashlib.sha1()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def is_ignored_dir(path: Path) -> bool:
    parts = {part for part in path.parts}
    return any(part in IGNORED_DIR_NAMES for part in parts)

def walk_files(root: Path, exts: Optional[Set[str]] = None) -> Iterable[Path]:
    for p in root.rglob("*"):
        if p.is_dir():
            continue
        if is_ignored_dir(p):
            continue
        if exts is None or p.suffix.lower() in exts:
            yield p

def find_asset_roots(root: Path) -> Tuple[List[Path], List[Path]]:
    """
    Retourne (public_dirs, src_asset_dirs) trouvés dans le monorepo.
    On détecte:
    - tout dossier nommé 'public'
    - tout dossier 'src/assets'
    """
    public_dirs: List[Path] = []
    assets_dirs: List[Path] = []

    for d in root.rglob("*"):
        if not d.is_dir():
            continue
        if is_ignored_dir(d):
            continue
        name = d.name.lower()
        if name == "public":
            public_dirs.append(d)
        # src/assets
        if name == "assets" and d.parent.name.lower() == "src":
            assets_dirs.append(d)

    # Dédupe / tri stable
    public_dirs = sorted(set(public_dirs))
    assets_dirs = sorted(set(assets_dirs))
    return public_dirs, assets_dirs

def resolve_public_path(public_dirs: List[Path], ref_path: str) -> Optional[Path]:
    """
    ref_path commence par /... (ex: /images/a.png).
    Dans un monorepo, plusieurs public/ possibles -> si ambigu, None.
    """
    rel = ref_path.lstrip("/")
    candidates = []
    for pub in public_dirs:
        cand = pub / rel
        if cand.exists():
            candidates.append(cand)
    if len(candidates) == 1:
        return candidates[0]
    return None

def resolve_relative_path(from_file: Path, ref_path: str) -> Optional[Path]:
    """
    ref_path relatif (./, ../ ou sans slash initial)
    """
    # Exclure protocole/aliases type next/image remote déjà filtrés par regex (http)
    base = from_file.parent
    cand = (base / ref_path).resolve()
    if cand.exists():
        return cand
    return None

def convert_image_webp(src: Path, dst: Path, quality: int, effort: int, lossless_for_alpha: bool) -> None:
    from PIL import Image

    with Image.open(src) as im:
        im.load()
        has_alpha = (im.mode in ("RGBA", "LA")) or ("transparency" in im.info)
        # WEBP: lossless utile pour PNG avec alpha si exigence qualité max
        save_kwargs = {"method": effort}
        if lossless_for_alpha and has_alpha:
            save_kwargs["lossless"] = True
        else:
            save_kwargs["quality"] = quality
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, "WEBP", **save_kwargs)

def convert_image_avif_via_pillow(src: Path, dst: Path, quality: int) -> None:
    """
    AVIF nécessite support PIL AVIF (pillow-avif-plugin). Si absent, lève ImportError.
    """
    from PIL import Image  # pillow-avif-plugin enregistre le codec
    with Image.open(src) as im:
        im.load()
        dst.parent.mkdir(parents=True, exist_ok=True)
        # Pillow AVIF: quality ~ 0-100 selon plugin; on reste simple
        im.save(dst, "AVIF", quality=quality)

def convert_images(
    image_files: List[Path],
    fmt: str,
    quality_webp: int,
    effort_webp: int,
    quality_avif: int,
    lossless_for_alpha: bool,
    dry_run: bool,
    delete_originals: bool,
) -> Tuple[List[ConvertItem], Dict[Path, Path]]:
    """
    Retourne (report_items, map_src_to_dst) uniquement pour ceux convertis/présents.
    """
    report: List[ConvertItem] = []
    src_to_dst: Dict[Path, Path] = {}

    for src in image_files:
        ext = src.suffix.lower()
        if ext in SKIP_EXTS:
            report.append(ConvertItem(str(src), "", "skipped_unsupported"))
            continue
        if ext not in SOURCE_EXTS:
            # ex: .bmp, .tiff -> on skip par prudence
            report.append(ConvertItem(str(src), "", "skipped_unsupported"))
            continue

        dst = src.with_suffix("." + fmt.lower())
        if dst.exists():
            report.append(ConvertItem(str(src), str(dst), "skipped_exists"))
            src_to_dst[src] = dst
            continue

        item = ConvertItem(str(src), str(dst), "converted")
        try:
            item.sha1_before = sha1_file(src)
            if not dry_run:
                if fmt == "webp":
                    convert_image_webp(src, dst, quality_webp, effort_webp, lossless_for_alpha)
                elif fmt == "avif":
                    convert_image_avif_via_pillow(src, dst, quality_avif)
                else:
                    raise ValueError(f"Unsupported format: {fmt}")
                item.sha1_after = sha1_file(dst)
                # Delete original after successful conversion
                if delete_originals:
                    src.unlink()
            src_to_dst[src] = dst
        except Exception as e:
            item.action = "error"
            item.error = repr(e)
        report.append(item)

    return report, src_to_dst

def backup_files(files: List[Path], root: Path, backup_dir: Path, dry_run: bool) -> None:
    for f in files:
        rel = f.relative_to(root)
        target = backup_dir / rel
        if dry_run:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target)

def patch_code_file(
    file_path: Path,
    root: Path,
    public_dirs: List[Path],
    src_to_dst: Dict[Path, Path],
    fmt: str,
    dry_run: bool
) -> PatchItem:
    """
    Patch les références .png/.jpg/.jpeg -> .webp|.avif si et seulement si:
    - le fichier source existe et a une correspondance dst (converti ou existant)
    - résolution non ambiguë (public multi -> skip)
    - pas d'URL externe
    """
    try:
        text = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        # On ignore les fichiers non-UTF8 (rare mais possible)
        return PatchItem(str(file_path), False, 0, error="non_utf8_skipped")
    original = text
    replacements = 0

    def replace_match_string(m: re.Match) -> str:
        nonlocal replacements
        prefix = m.group("prefix")
        path = m.group("path")
        ext = m.group("ext")
        suffix = m.group("suffix") or ""
        closer = m.group("closer")

        full_ref = path + ext  # sans suffix
        # Ignore si déjà format cible ou extension non reconnue (regex assure)
        # Résolution public absolue
        resolved_src: Optional[Path] = None
        if full_ref.startswith("/"):
            resolved_src = resolve_public_path(public_dirs, full_ref)
        else:
            resolved_src = resolve_relative_path(file_path, full_ref)

        if not resolved_src:
            return m.group(0)

        # Vérifie mapping -> dst
        dst = src_to_dst.get(resolved_src)
        if not dst:
            # si le fichier existe mais pas converti (ext non support ou skip)
            return m.group(0)

        # Si dst n'existe pas en dry-run, on accepte quand même (prévisualisation)
        if not dry_run and not dst.exists():
            return m.group(0)

        new_ref = (path + "." + fmt) if path.lower().endswith(ext.lower()) is False else (path + "." + fmt)
        # En pratique path ne contient pas ext ici (regex sépare), donc:
        new_ref = path + "." + fmt

        replacements += 1
        return f"{prefix}{new_ref}{suffix}{closer}"

    # Patch des strings
    text = ASSET_REF_RE.sub(replace_match_string, text)

    # Patch CSS url(...) (en plus, car ASSET_REF_RE ne couvre pas tout)
    def replace_match_css(m: re.Match) -> str:
        nonlocal replacements
        q = m.group("q") or ""
        path = m.group("path")
        ext = m.group("ext")
        suffix = m.group("suffix") or ""

        full_ref = path + ext
        resolved_src: Optional[Path] = None
        if full_ref.startswith("/"):
            resolved_src = resolve_public_path(public_dirs, full_ref)
        else:
            resolved_src = resolve_relative_path(file_path, full_ref)

        if not resolved_src:
            return m.group(0)

        dst = src_to_dst.get(resolved_src)
        if not dst:
            return m.group(0)
        if not dry_run and not dst.exists():
            return m.group(0)

        replacements += 1
        new_ref = path + "." + fmt + suffix
        return f"url({q}{new_ref}{q})"

    text = CSS_URL_RE.sub(replace_match_css, text)

    changed = text != original
    if changed and not dry_run:
        file_path.write_text(text, encoding="utf-8")

    return PatchItem(str(file_path), changed, replacements)

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="Chemin racine du monorepo")
    ap.add_argument("--format", choices=["webp", "avif"], required=True, help="Format cible")
    ap.add_argument("--dry-run", action="store_true", help="N’écrit rien, affiche/report uniquement")
    ap.add_argument("--backup", action="store_true", help="Sauvegarde les fichiers modifiés")
    ap.add_argument("--report", default="img-migrate-report.json", help="Chemin du report JSON")
    ap.add_argument("--quality-webp", type=int, default=85, help="Qualité WEBP (lossy)")
    ap.add_argument("--effort-webp", type=int, default=6, help="Effort WEBP 0-6")
    ap.add_argument("--quality-avif", type=int, default=60, help="Qualité AVIF (plugin Pillow)")
    ap.add_argument("--lossless-for-alpha", action="store_true",
                    help="WEBP lossless pour images avec alpha (souvent PNG)")
    ap.add_argument("--delete-originals", action="store_true",
                    help="Supprime les images sources après conversion réussie")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    fmt = args.format.lower()

    public_dirs, assets_dirs = find_asset_roots(root)
    asset_search_dirs = public_dirs + assets_dirs

    # Liste images à convertir
    image_files: List[Path] = []
    for base in asset_search_dirs:
        for f in walk_files(base):
            if f.suffix.lower() in SKIP_EXTS:
                continue
            image_files.append(f)

    # Convert
    convert_report, src_to_dst = convert_images(
        image_files=image_files,
        fmt=fmt,
        quality_webp=args.quality_webp,
        effort_webp=args.effort_webp,
        quality_avif=args.quality_avif,
        lossless_for_alpha=args.lossless_for_alpha,
        dry_run=args.dry_run,
        delete_originals=args.delete_originals,
    )

    # Patch code
    code_files = [p for p in walk_files(root, CODE_EXTS)]
    patch_report: List[PatchItem] = []

    changed_files: List[Path] = []
    for cf in code_files:
        item = patch_code_file(cf, root, public_dirs, src_to_dst, fmt, args.dry_run)
        patch_report.append(item)
        if item.changed:
            changed_files.append(cf)

    # Backup
    backup_path = None
    if args.backup and changed_files:
        ts = time.strftime("%Y%m%d-%H%M%S")
        backup_path = root / f".img-migrate-backup/{ts}"
        backup_files(changed_files, root, backup_path, args.dry_run)

    # Report JSON
    report_obj = {
        "root": str(root),
        "format": fmt,
        "dry_run": args.dry_run,
        "found_public_dirs": [str(p) for p in public_dirs],
        "found_assets_dirs": [str(p) for p in assets_dirs],
        "conversions": [asdict(x) for x in convert_report],
        "patches": [asdict(x) for x in patch_report],
        "backup_dir": str(backup_path) if backup_path else None,
        "stats": {
            "images_scanned": len(image_files),
            "converted": sum(1 for x in convert_report if x.action == "converted"),
            "skipped_exists": sum(1 for x in convert_report if x.action == "skipped_exists"),
            "convert_errors": sum(1 for x in convert_report if x.action == "error"),
            "code_files_scanned": len(code_files),
            "files_changed": sum(1 for x in patch_report if x.changed),
            "total_replacements": sum(x.replacements for x in patch_report),
        }
    }

    if not args.dry_run:
        (root / args.report).write_text(json.dumps(report_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        print(json.dumps(report_obj["stats"], indent=2, ensure_ascii=False))

    # Exit code non bloquant (continuer), mais on expose erreurs dans report
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
