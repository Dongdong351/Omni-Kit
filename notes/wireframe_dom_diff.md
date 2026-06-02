# Wireframe DOM Diff Notes

## Scope

Applied `codex_handoff_12_wireframe_dom_diff.md` as a DOM alignment pass on the PC React screens. This pass focused on deleting extra panels, renaming headings/classes/ids, and reordering direct children to match the wireframe sections.

## Completed Screens

| Screen | Main actions |
| --- | --- |
| WS-002 Dashboard | Removed non-wireframe role banner and navigation action, added fleet buttons, fixed stat chips to 전체/정상/오류/고장/오프라인, moved unread alert stats to the dashboard log panel. |
| WS-003 Control | Removed extra maintenance/gripper/STT panels, kept 3D canvas inside `robot-stage`, aligned header actions and TCP/조인트/빠른 실행 tab panes. |
| WS-004 Job Edit | Aligned 3-column layout, job list tools, job info buttons, selected-step coordinate editor, step list, and mounted command palette ids. |
| WS-005 Job Run | Replaced batch UI with STEP 1/2/3 flow, N회/∞ mode toggle, speed pill, run/stop buttons, and persistent progress block. |
| WS-006 History | Added filter panel, table columns, and detail `ol.step-detail` structure. |
| WS-007 Alerts | Removed metric summary, aligned list/detail panels, three filters, ack button, and popup stack ids. |
| WS-012 Profile | Aligned profile rows, editable name/address fields, and site role list. |
| WS-013 Devices | Added admin role banner and single devices table with wireframe column order. |
| WS-014 MFA | Added admin role banner and 3-panel MFA grid. |
| WS-009 Sessions | Added admin role banner, filter panel, list/detail split, revoke reason input, and revoke button. |
| WS-016 Site | Replaced prior management layout with overview/groups/members/direct-add 4-panel grid. |
| WS-019 Tool & I/O | Removed Robot/Gripper model master panels, replaced with tool list, tool configuration, and I/O mapping panels. |
| WS-001/011/022 Auth | Aligned auth card classes, labels, brand mark, approval steps, and device info structure. |

## Validation

- `cd web/frontend && npm run build` passed.
- Static grep confirmed `role-banner` only appears on admin-only screens: devices, sessions, mfa, site-mgmt, tool-io.
