# img-migrate-next — Image Format Migration for Next.js (WEBP / AVIF)

**img-migrate-next** is a Python-based utility designed to **standardize image formats** in a **Next.js monorepo (App Router)** by converting images to **WEBP or AVIF** and **safely updating all frontend code references**.

The tool is built to be **safe-by-default**, **cross-platform**, and suitable for **production and CI workflows**, with dry-run, backup, and reporting capabilities.

---

## Purpose

- Convert legacy images (`png`, `jpg`, `jpeg`) to modern formats (`webp` or `avif`)
- Preserve **visual quality** (no resizing, transparency kept)
- Automatically update image references across the frontend codebase
- Avoid breaking changes via strict safety rules
- Fully compatible with **Next.js monorepos**

---

## Scope

### Scanned directories
- All `public/` directories
- All `src/assets/` directories  
- Anywhere in the monorepo

### Supported image types

| Type | Action |
|---|---|
| `.png` | Converted |
| `.jpg / .jpeg` | Converted |
| `.gif` | Ignored |
| `.svg` | Ignored |
| `.ico` | Ignored |

### Output rules
- Same filename, same directory  
  `logo.png → logo.webp`
- No resizing
- Transparency preserved
- Conversion skipped if target file already exists

---

## Code updates

The script updates image references in the following file types:

- `ts`, `tsx`
- `js`, `jsx`
- `css`
- `mdx`
- `json`

### Supported patterns
- `src="/images/logo.png"`
- `import logo from "./logo.png"`
- `require("./image.jpg")`
- `new URL("./img.png", import.meta.url)`
- `url("/images/bg.jpg")`

### Explicitly ignored
- External URLs (`https://...`)
- `next/image`, `srcset`, `<picture>`
- Paths without extensions
- Ambiguous `public/` resolution (multiple matches)

---

## Installation

### Recommended setup: Docker + Docker Compose

No local Python dependencies required.

#### Dockerfile

```dockerfile
FROM python:3.12-slim

# Required for WEBP and AVIF support
RUN pip install --no-cache-dir Pillow pillow-avif-plugin

WORKDIR /repo

COPY img_migrate.py /repo/img_migrate.py

ENTRYPOINT ["python", "/repo/img_migrate.py"]
```

---

## Usage

### Basic Command Structure

```bash
python img_migrate.py --format <FORMAT> [OPTIONS]
```

### Required Arguments

| Argument | Values | Description |
|----------|--------|-------------|
| `--format` | `webp` \| `avif` | Target image format (required) |

### Optional Arguments

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `--root` | path | `.` | Root directory of the monorepo |
| `--dry-run` | flag | disabled | Preview changes without writing files |
| `--backup` | flag | disabled | Create timestamped backup of modified code files |
| `--report` | path | `img-migrate-report.json` | Output report file path |
| `--quality-webp` | int (0-100) | `85` | WebP quality level (lossy mode) |
| `--effort-webp` | int (0-6) | `6` | WebP compression effort (higher = slower) |
| `--quality-avif` | int (0-100) | `60` | AVIF quality level |
| `--lossless-for-alpha` | flag | disabled | Use WebP lossless for images with transparency |
| `--delete-originals` | flag | disabled | **Delete source images after successful conversion** |

---

## Usage Examples

### Convert to WebP (Default Quality)

```bash
python img_migrate.py --format webp
```

Converts all PNG/JPG images to WebP with quality 85 and effort 6.

### Convert to WebP with Custom Quality

```bash
python img_migrate.py --format webp --quality-webp 90 --effort-webp 4
```

Higher quality (90) with faster compression (effort 4).

### Convert to WebP with Lossless Alpha

```bash
python img_migrate.py --format webp --lossless-for-alpha
```

Uses lossless WebP for PNG images with transparency, lossy for others.

### Convert to AVIF

```bash
python img_migrate.py --format avif
```

Converts all PNG/JPG images to AVIF with quality 60.

### Convert to AVIF with Custom Quality

```bash
python img_migrate.py --format avif --quality-avif 75
```

Higher quality AVIF output.

### Dry-Run Preview

```bash
python img_migrate.py --format webp --dry-run
```

Shows what would be converted and updated without making changes. Report printed to console.

### With Backup

```bash
python img_migrate.py --format webp --backup
```

Creates timestamped backup directory at `.img-migrate-backup/YYYYMMDD-HHMMSS/` with all modified code files.

### Custom Root Directory

```bash
python img_migrate.py --format webp --root /path/to/monorepo
```

Scans and converts images in specified directory instead of current directory.

### Custom Report Path

```bash
python img_migrate.py --format webp --report ./reports/migration.json
```

Saves report to custom location.

### Delete Original Images After Conversion

```bash
python img_migrate.py --format webp --delete-originals
```

**⚠️ Warning:** Automatically deletes source PNG/JPG files after successful conversion to WebP. Use with caution!

### Delete Originals with Backup (Recommended)

```bash
python img_migrate.py --format webp --delete-originals --backup
```

Safer approach: creates backup of modified code files before deleting original images.

---

## All Possible Argument Combinations

### WebP Combinations

#### Basic WebP
```bash
python img_migrate.py --format webp
```

---

## Docker Compose Usage

Create a `docker-compose.yml`:

```yaml
version: '3.8'

services:
  img-migrate:
    build: .
    volumes:
      - .:/repo
    working_dir: /repo
    command: python img_migrate.py --format webp --backup
```

Run with:

```bash
docker-compose run --rm img-migrate
```

Or with custom arguments:

```bash
docker-compose run --rm img-migrate python img_migrate.py --format avif --quality-avif 75 --backup
```

---

## Quality Guidelines

### WebP Quality Recommendations

| Quality | Use Case | File Size |
|---------|----------|-----------|
| 60-75 | Web thumbnails, icons | Very small |
| 75-85 | General web images (default: 85) | Small-medium |
| 85-95 | High-quality photos | Medium-large |
| 95+ | Archival, lossless | Large |

### WebP Effort Recommendations

| Effort | Speed | Compression | Recommended For |
|--------|-------|-------------|-----------------|
| 0 | Very fast | Low | CI/CD pipelines, quick testing |
| 3 | Fast | Medium | Development |
| 4-5 | Moderate | Good | Production builds |
| 6 | Slow | Best | Final optimization (default) |

### AVIF Quality Recommendations

| Quality | Use Case | File Size |
|---------|----------|-----------|
| 40-50 | Thumbnails, icons | Very small |
| 50-65 | General web images (default: 60) | Small-medium |
| 65-80 | High-quality photos | Medium-large |
| 80+ | Archival, high-fidelity | Large |

---

---

## Safety Notes

### Using `--delete-originals`

**⚠️ Important:** The `--delete-originals` flag permanently deletes source images after successful conversion.

**Best practices:**
- Always run with `--dry-run` first to preview changes
- Use `--backup` to save modified code files before deletion
- Test on a small subset or branch first
- Ensure your repository is committed or backed up
- Images are only deleted after successful conversion (errors are preserved)

**What gets deleted:**
- ✅ PNG/JPG files successfully converted to WebP/AVIF
- ❌ Images that failed conversion (preserved)
- ❌ Images already in target format (skipped)
- ❌ GIF/SVG/ICO files (never touched)

---

## Report Output

The generated `img-migrate-report.json` contains:

```json
{
  "root": "/path/to/repo",
  "format": "webp",
  "dry_run": false,
  "found_public_dirs": ["/path/to/repo/public"],
  "found_assets_dirs": ["/path/to/repo/src/assets"],
  "conversions": [
    {
      "src": "/path/to/image.png",
      "dst": "/path/to/image.webp",
      "action": "converted",
      "sha1_before": "abc123...",
      "sha1_after": "def456..."
    }
  ],
  "patches": [
    {
      "file": "/path/to/component.tsx",
      "changed": true,
      "replacements": 2
    }
  ],
  "backup_dir": "/path/to/.img-migrate-backup/20250225-133800",
  "stats": {
    "images_scanned": 45,
    "converted": 42,
    "skipped_exists": 2,
    "convert_errors": 1,
    "code_files_scanned": 120,
    "files_changed": 18,
    "total_replacements": 47
  }
}
```
