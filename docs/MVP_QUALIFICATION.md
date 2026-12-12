# MVP qualification

Measurements are from the development laptop on 12 December 2026. The machine has an Intel Core i5-10210U, about 7.6 GiB usable RAM, Arch Linux, Omarchy on Wayland and Qt 6.12.

| Gate | Evidence |
|---|---|
| Plan feasibility | 1,000 deterministic generated scenarios with fixed commitments, pins, varying demand and deadlines. Database tests also cover stale previews, missed blocks and an applied block completed from FocusForge. |
| Populated-profile preview | 500 active leaves across a 14-day plan. After profiling and optimizing priority calculation, median 462 ms and p95 686 ms across 30 runs. Initial p95 was 1,640 ms. |
| Populated-profile Today queries | Median 30 ms and p95 42 ms across 30 runs. The measurement covers SQLite reads and model construction. |
| Startup and activation | 30 Wayland launches against the synthetic profile. Median 593 ms and p95 989 ms to window shown. First observed run 716 ms. The filesystem cache state was uncontrolled. A second concurrent invocation activated the primary without creating another window. |
| Idle resource use | 77,070 KiB proportional set size and 0.080% of one core over the follow-up 300-second Wayland check. |
| Profile recovery | A synthetic profile restored into a separate directory with 12 teaching periods, 120 subjects, 6,000 leaves, 30,000 sessions, 100,000 segments and over 40,000 plan blocks. A simulated failed pointer publication preserved the original profile. A killed writer recovered its last durable focus checkpoint. |
| Preview responsiveness | In the follow-up populated Wayland run, the preview appeared in 684 ms. A 20 ms Qt heartbeat had a 28 ms p95 interval and a 99 ms maximum after batching preview rows and paging older agenda blocks. The later 0.2.1 check measured plan cancellation on the same fixture. Across 30 synthetic Wayland clicks, input dispatch p95 was 6.2 ms and click-to-cancellation p95 was 52.4 ms. |
| Compact GUI | An offscreen Qt test verifies keyboard tab navigation at 800×600 with double-size text. The study workflow exercises keyboard start and finish. The README screenshot uses a separate synthetic academic profile at 1366×768. |

The remaining release gates include independent student walkthroughs, manual assistive-technology checks, real suspend and resume, controlled cold startup and a clean pacman installation and upgrade. A disposable fakeroot transaction covers pacman package lifecycle without testing real system hooks. The Arch package built with dependency checks enabled. Its application files updated the existing per-user Omarchy install and the launcher passed a Wayland smoke test using a temporary profile. Root elevation was unavailable.
