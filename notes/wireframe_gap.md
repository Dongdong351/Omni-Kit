# Wireframe Gap Notes

| Screen | Wireframe baseline | Current React gap before patch | Patch direction |
| --- | --- | --- | --- |
| WS-002 Dashboard | 7:3 fleet + alerts grid, fleet select controls, 5 stat chips, selectable robot cards, unread alert chips | Metric cards + simple list only; no fleet selection or bulk stop confirmation | Replace with `dashboard-grid`, stat chips, robot-card grid, ActionDialog stop flows |
| WS-003 Control | 2-column 3D preview + tabbed TCP/joint/quick controls, speed pill, maintenance and voice controls | 3D viewer plus separate simple panels; no tabbed jog stack or editable quick presets | Add SpeedPill, AxisJogStack, QuickActionGrid and preserve URDF viewer/WS pattern |
| WS-004 Job Edit | 3-column job list / editor / step list with coordinate editor and step command palette | 2-column list/edit plus simple step list | Add client-side step draft editor and palette modal while keeping existing APIs |
| WS-005 Job Run | 3-step flow with job selection, robot selection, run mode, progress/fleet status | Minimal 3 cards with batch checkbox | Rebuild as `job-run-grid`, mode toggle, speed pill, progress block |
| WS-019 Tool & I/O | 3-column tool list, tool configuration form, I/O mapping table | Mixed model/tool cards with hard-coded create calls | Move to Tool + config + I/O layout; remove dummy create API calls and keep local I/O rows |

Additional PC screens (`WS-006`, `WS-007`, `WS-009`, `WS-012`, `WS-013`, `WS-014`, `WS-016`, auth screens) need class/IA alignment rather than new backend behavior.
