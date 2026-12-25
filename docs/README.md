# Nyimbo Releases Website

Multi-page static website and live download tracker for **Nyimbo** (`sokojames/nyimbo`), powered directly by the public GitHub Releases API — no backend, database, or build step required.

## Pages

- **`docs/index.html` (Downloads)** — Shows only the latest available release with direct **Windows** and **Linux** download buttons (no redirect to GitHub's website UI), plus a compact live download total strip.
- **`docs/releases.html` (Releases)** — Shows all available releases, combined download totals (`All Versions` / `Stable`), an interactive SVG version chart, platform split, search/filter/sort controls, SHA-256 copy buttons, and expandable release notes.
- **`docs/features.html` (Features)** — Screenshots gallery with fullscreen lightbox (Prev/Next/Esc) plus interactive previews of Nyimbo's synced lyrics, 10-band EQ presets, and all 5 native themes from `config/themes.py`.

## Adding Screenshots

1. Drop PNG/JPG/WebP files into `docs/assets/screenshots/`.
2. Add an entry for each image in `docs/screenshots.js`.

## Deploy on GitHub Pages

1. Push this repository to GitHub.
2. Open **Settings → Pages**.
3. Choose **GitHub Actions** (uses `.github/workflows/pages.yml`) or **Deploy from a branch** → `main`, folder `/docs`.
4. Your site will be live at `https://sokojames.github.io/nyimbo/`.
