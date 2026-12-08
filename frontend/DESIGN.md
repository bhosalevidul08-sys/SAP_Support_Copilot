# SAP Support Copilot design system

The interface is a calm instrument panel. Warm neutrals separate work surfaces, teal identifies actions and selection, and orange highlights SOP references. Evaluated failures use danger red and pending SME work uses amber. Always spell out these states.

## Tokens

| Role | Light | Dark |
| --- | --- | --- |
| Ground | #F6F5F2 | #0E1214 |
| Surface | #FFFFFF | #151B1E |
| Raised | #FBFAF8 | #1B2327 |
| Divider | #E3E1DB | #263036 |
| Ink | #14181B | #E8ECEE |
| Muted | #5B646B | #93A1A9 |
| Primary | #0F766E | #2DD4BF |
| Primary tint | #D9F0EC | #123530 |
| Accent | #E8590C | #FB923C |
| Accent tint | #FDE7DB | #3A2314 |

Use a deeper orange for small text in light mode. Success, warning, danger and info each use a labeled foreground and soft background. Incident references use teal and SOP references use orange. Module tags use named, softly tinted colors with their module label visible.

## Typography and geometry

Use a local system sans stack and Cascadia Mono or the platform monospace for codes and identifiers. Use tabular figures for metrics. The scale is 12px metadata, 14px body, 16px section titles, 24px page titles, and 32px KPI values. Keep long prose near 70 characters per line.

Space controls and cards on a 4px grid using 4, 8, 12, 16, 24 and 32px steps. Use 8px control and 12px panel radii. Hairline edges carry structure. Elevation 1 is for panels, 2 for menus and 3 for dialogs or drawers. Use a stronger border for input boundaries and a visible teal focus outline.

## Patterns and motion

Use a compact navigation rail and header. Keep the synthetic-data badge visible across screen sizes. Use real buttons for actions and labeled controls for filters. Keep selected, disabled, loading and error states distinct. Stream text with a polite live region and a steady reading position. Use connected routing nodes, a vertical resolution timeline, and meters with readable percentages. Keep chart labels, targets and statuses visible in both themes.

Transitions use 120–200ms ease-out. Use short reveals, drawer slides, animated meter fills and a subdued skeleton shimmer. Respect reduced motion globally. Responsive layouts stack panes while retaining all actions. Wide data tables scroll inside their own containers.
