# AnomalyGuard design system

Obsidian uses pure black, and Porcelain uses pure white. CSS custom properties define surfaces, borders, readable foregrounds, actions and status colors. Champagne is reserved for active navigation, focus outlines and measured chart emphasis. Green denotes a healthy connection or verified state. Amber denotes a pending decision or an explicit demo. Red denotes errors or flagged classifications. Each signal includes text.

- Typography uses locally bundled Geist Sans and Geist Mono from Fontsource under the SIL Open Font License. System fonts are available as fallbacks. Numbers and timestamps use tabular mono figures. Titles sit around 29–37 px and body text sits around 14 px.
- The workspace has a 232 px desktop sidebar, a 70 px tablet rail and a keyboard-accessible mobile navigation drawer. Content stays within a 1516 px maximum width. Tables adapt key columns and can scroll inside their own regions.
- Gap sizes follow the 4 px spacing scale. Panels and inputs use quiet borders and 6–10 px corners. Reusable buttons, form controls, panels, metrics, status labels and details share these tokens.
- Theme and reduced-motion preference are read before the app paints. CSS honors the system motion setting and the explicit Reduce motion option. The app uses native dialogs for focus management and includes keyboard-selectable tabs and chart data alternatives.
- A chart displays measured or explicitly synthetic data only when data is present. Recent status and errors are communicated in text. Technical evidence is available on demand in the model and evaluation views.
