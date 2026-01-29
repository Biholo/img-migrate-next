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
