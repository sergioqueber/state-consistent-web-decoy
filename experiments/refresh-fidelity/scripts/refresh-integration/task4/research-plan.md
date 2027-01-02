# Plan for the final research evaluation

Freeze the validated implementation only after the team reviews Task 4. Pin the four STANNER conditions to their independently verified revisions. Keep original SNARE/TANNER and OpenCanary as external baseline conditions, and use genuine Flask/Waitress and aiohttp services as controls. Record the pinned modules, dependencies, fixture hashes and manifests before running each condition. Keep Task 4 and historical development archives as provenance and reproduction checks. Collect a new archive for the final evaluation.

| Research dimension | Primary comparison | Controls and interpretation |
| --- | --- | --- |
| Fingerprintability | Run the existing validated detector mechanisms on the same supported external HTTP interface. Report confirmed matches, confirmed negatives, inconclusive outcomes, failed execution and unsupported coverage separately. | Sham or unchanged publication, genuine services, stock SNARE/TANNER and OpenCanary. Count correlated signatures based on one mechanism once in the mechanism-level comparison. Keep the existing detector and template revisions and a fixed request budget across comparable conditions. |
| State consistency | Use external request sequences across pre-publication, post-publication and restart. Score current, historical, cross-page and visitor-state observations against an independent plan. | Include genuine changed, unchanged and different publication schedules, including legitimate visitor isolation. Distinguish stale observed state from missing or invalid observations. Lifecycle telemetry can verify the experiment and remains outside external detector inputs. |
| Resource consumption | Reuse Task 4's separated common-load, polling, update and failure measurement protocols. Run fresh independent repetitions and aggregate first at the repetition level. | Report latency distribution, correctly completed throughput, error and timeout rates, CPU, working-set memory, persistent bytes and origin work. Record background workload, query coverage and instrumented phases separately. |

Use a 2×2 comparison where profiles, coverage and workloads are equivalent:

| Condition | HTTP fidelity | Automatic refresh |
| --- | --- | --- |
| A | Off | Off |
| B | On | Off |
| C | Off | On |
| D | On | On |

For common comparable endpoints, report B minus A and D minus C for fidelity, and C minus A and D minus B for refresh-capable workloads with equivalent profiles and outcomes given their scheduled capabilities. Where all four cells support the metric, report the difference of these differences and its repetition-level variability. Refresh-driven state changes, the query-only capability of D, and condition-specific cache or routing behaviors can limit a causal interpretation. Label these outcomes explicitly as capability comparisons. Original SNARE/TANNER and OpenCanary remain contextual baselines. Do not assign missing capabilities a fictitious failure score or include those controls in the factorial contrasts.

Predeclare site fixtures, deployment configuration, publication schedules, request budgets, fixed detector revisions, primary outcomes, valid-run rules and adjudication of duplicates and inconclusive results. Include a comparable proxied condition and the existing direct condition for signatures affected by nginx. Preserve the default-skin study as a configuration-dependent sensitivity analysis. Randomise or counterbalance run order. Use independent replicates across representative sites or fixtures and report variation between replicates. Measure false-positive rates against genuine controls and separate exploratory behavioural patterns from independently validated detection. Freeze the suite before collecting final outcomes and retain every raw record used to regenerate the comparisons.

The historical reference mechanisms were the SNARE session cookie, OpenCanary homepage redirect, reserialized stock error page, cloned server header and response header order, and default OpenCanary error footer. Preserve the configuration dependencies documented in the historical report. Two signatures of the SNARE session cookie contribute one mechanism. Keep the prior exploratory OPTIONS, identical-404 and cookie-replay observations separately labelled. A completed check with no conclusive verdict remains inconclusive, including where a tool did not exercise the intended request.
