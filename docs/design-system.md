# Glassbox visual system

## Direction and audit — 2026-10-18

User-authorized frontend and brand work within M6; no backend or model changes.
Turion Space was inspected in a browser: cinematic full-bleed imagery, numbered
editorial sections, generous negative space, restrained navigation. Its computed
headings use Funnel Display, weight 500, 72px/-2.16px tracking for the hero and
64px/-1.92px for section headings. No source CSS, imagery or font files were copied.

Glassbox adopts cinematic technical minimalism: navy fields, cyan actions,
fine dividers, large medium-weight headlines and readable dense workspace panels.
Use Funnel Display (SIL OFL 1.1) from Fontsource for headings, existing Geist
(SIL OFL 1.1) for UI and JetBrains Mono (SIL OFL 1.1) for technical values.
Fonts are self-hosted; retain license notices. Two main families plus monospace.

Palette: background #070D18, secondary #0C1727, elevated #122238,
text #EDF5FF, muted #91A5BE, cyan #52D6ED, blue #397BFA. Light mode
retains the same blue/cyan identity with darker accessible action colors.
Shared HSL semantic tokens feed existing Tailwind and workspace components.
Marketing uses a fluid 1440px grid, 24–64px gutters and deliberately varied
split, full-width and report-like sections. Controls retain compact radii.
Motion is short and optional; reduced-motion disables it.

The exact user PNG is the brand source. Deterministic raster derivatives retain
its alpha and proportions. No generated replacement logo or false vector asset.
Original generated artwork illustrates transparent infrastructure, never results.
Product views must be real browser captures with dataset/experiment provenance.

Existing shared Button, Input, Select, Tabs, DataTable, Dialog, Tooltip,
EmptyState, Loading, StatusBadge and PageHeading remain the component foundation.
Add Logo and a centralized Flaticon Uicons Regular Rounded registry. Preserve
required visible Flaticon attribution and the distributed license. Do not ship
the entire icon font when selected SVGs suffice.

## Plan and files

1. Audit: this document; record the reference and licensed asset choices.
2. Brand: frontend/public/brand, frontend/src/brand.css, components/Logo.tsx,
   components/icons.tsx, font imports, index.html and package lock.
3. Landing: pages/LandingPage.tsx and landing.css; lazy public / and /welcome
   routes, with the existing overview at /workspace and all other URLs retained.
4. Consistency: existing shared UI and workspace token consumers; no API changes.
5. Verify: frontend unit/lint/type/build, landing browser checks at
   375/768/1024/1280/1536/1920, real project and leakage browser regressions;
   update this record, CHANGELOG and STATE; local phase commits only.

## Sources

- Reference: https://www.turionspace.com/
- Heading license: https://fontsource.org/fonts/funnel-display/about
- Icons and attribution: https://www.flaticon.com/uicons/get-started/
- Logo: user-supplied `C:/Users/Lenovo/Desktop/Glass Cube Analytics Icon.png`.
- Asset sizes, license notices, icon map, original-image prompts and screenshots:
  see [brand assets](brand-assets.md).
