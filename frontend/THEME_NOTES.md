# Aurora Night theme (visual-only update)

Changed files (everything else is untouched):
- `index.html`: theme colour, dark colour-scheme, Google Fonts (Bricolage Grotesque + Figtree) with system fallbacks
- `src/styles.css`: original layout rules kept; a new theme layer is appended at the end of the file
- `src/ops-field-map.svg`: recoloured and animated hero illustration

`App.tsx`, `main.tsx`, API calls, state, routing and `package.json` are unchanged: no new dependencies.

Rollback: restore `index.html`, `src/styles.css` and `src/ops-field-map.svg` from git or your backup.
Reduced-motion users (OS setting) get the same look without movement.
