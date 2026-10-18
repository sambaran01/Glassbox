# Glassbox web brand assets

## Type and icon licenses

- Display: Funnel Display Variable, served locally through Fontsource,
  SIL Open Font License 1.1. Heading reference measurements were inspected
  from Turion Space's rendered Funnel Display headings; no font files were
  copied from the reference site.
- Product UI: the existing Geist Variable, SIL Open Font License 1.1.
- Technical values: the existing JetBrains Mono Variable, SIL Open Font
  License 1.1.
- Icons: Flaticon Uicons Regular Rounded, `@flaticon/flaticon-uicons@3.3.1`.
  The shipped registry contains converted paths for 33 selected Uicons. The
  original Flaticon package license is retained in
  `frontend/public/brand/licenses/flaticon.txt`; attribution appears in the
  workspace sidebar and public footer, with direct links to Flaticon.
  Source mapping is `frontend/public/brand/icon-sources.json`. The visible
  attribution follows the [official Uicons guide](https://www.flaticon.com/uicons/get-started/).
- Font license files are retained under `frontend/public/brand/licenses/`.

## Supplied logo and generated imagery

The original user PNG is preserved as
`frontend/public/brand/logo-original.png`. `logo.png` is its alpha-preserving
transparent derivative. WebP marks are provided at 64, 128, 256 and 512 pixels.
The source-cropped image also supplies a valid ICO plus PNG icons at 16, 32 and
180 pixels. These remain raster images; they are not represented as vector art.
`scripts/prepare_brand.py` regenerates them from an explicit original file path.
To rerun it, install the asset-tooling packages with `python -m pip install
Pillow fonttools`, install frontend dependencies with `npm ci`, then pass the
original PNG, for example:
`python scripts/prepare_brand.py "C:\Users\Lenovo\Desktop\Glass Cube Analytics Icon.png"`.
These are build-time tooling packages; they are not application runtime
dependencies.

Three original images were generated for this project and converted to 640,
960 and 1536 pixel responsive WebP variants. The hero imagines loose glass data
tiles being sorted into precise transparent layers. The verification artwork
uses an optical light path through aligned planes. The reproducibility artwork
uses aligned translucent layers over a machined base. They contain no product
screens, text, chart, result or measurement.

The product gallery uses six real browser captures from the local workspace:
overview, leakage review, the persisted Decision Ledger panel, a completed
training run, its recorded model results, and its generated-artifact view.
Original PNG captures and `provenance.json` are retained in
`docs/design-review/real-product/`; optimized WebP copies power the landing
page. The experiment and projects are identified in that provenance record.

Prompts used:

1. Hero: “Create an original premium cinematic 3D illustration for Glassbox,
   a transparent machine-learning engineering platform. Wide landscape
   1536x1024 composition. An exquisite exploded architectural assembly of thin
   optical glass planes and precision-machined translucent icy cyan data
   conduits, forming an open structured pathway from disordered tiny glass
   tiles into neatly aligned transparent layers. Right-weighted composition,
   left third nearly empty deep navy #070D18 for website headline. Dark navy
   studio background fading seamlessly to near black, electric blue edge
   refraction, restrained cyan illumination, realistic optical materials,
   sharp industrial detail, museum-quality product photography, dramatic low
   grazing light, strong negative space. No cube logo, no text, no letters,
   no numbers, no charts, no screens, no UI, no metrics, no particles floating
   randomly, no purple. This is conceptual brand artwork, not a product
   screenshot.”
2. Verification: “Premium editorial 3D still-life for a transparent ML
   engineering brand. Wide landscape. Macro view of three separated thin
   optical glass inspection plates aligned precisely above a dark navy
   precision-machined base. One narrow icy cyan light beam passes through them,
   revealing fine etched internal structure. Exquisite realistic refraction,
   electric blue edges, deep #070D18 studio background, restrained light,
   sharp focus on glass, minimalist composition with negative space. No text,
   no symbols, no charts, no UI, no numbers, no cube logo, no random particles,
   no purple. Conceptual artwork about verification, not a scientific
   measurement. Consistent cinematic industrial photography.”
3. Reproducibility: “Original cinematic 3D editorial illustration for
   transparent ML infrastructure. Wide landscape: a precisely aligned stack
   of thin rectangular optical glass sheets, suspended a few millimeters above
   a machined dark navy platform. Each sheet has tiny luminous cyan edge traces
   that align exactly through the layers, a visual metaphor for reproducible
   execution. Photoreal materials, sharp polished edges, icy blue refraction,
   black navy #070D18 studio, restrained grazing light, sophisticated minimal
   industrial photography, much negative space. No text, no interface, no
   charts or metrics, no logos, no cube, no purple, no floating particles.
   Match premium glass technical brand art.”

## Evidence screenshots

`docs/design-review/` holds browser-captured full-page views at 375, 768, 1280
and 1536 pixels, plus the open mobile navigation and viewport measurements
through 1920 pixels. `landing-hero-{width}.png` contains the matching top-of-page
view for each saved width. The capture test scrolls through the page first so all
one-time reveals are visible in the saved files. It verifies the responsive
menu, internal links, workspace CTA, favicon payloads, reduced motion, keyboard
skip link, font, product screenshots and horizontal overflow.
`docs/design-review/real-product/` holds real app captures with a provenance
record; those images come from the local PostgreSQL-backed service, not a
mockup. No performance claim derives from a generated visual.
