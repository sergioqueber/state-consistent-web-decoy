# Integration Task 4 — Combined validation and performance assessment

The production source under test is the clean Task 3 checkpoint `8c9c52ddc35ab7d927da2cbf09a3f211481697e1`. Its Docker image is `sha256:20831536bd292ec5d109acfeb25689360f11aebaed98e457887321998da635d7`. All 62 committed SNARE source, launcher and test blobs matched this image, with 54 Windows line-ending normalizations. The Task 3 evidence also confirmed 119 test passes, four existing skips, 13 independent groups, 56 lab tests, 60 query wire observations, the offline Task 2 snapshot migration check, 480 historical observations, 280 unchanged comparisons, 49 clone comparisons, 22 publication observations, 15 live TANNER query/session probes and no remaining Task 3 Docker experiment resources. The Task 3 progress record and commit diff preserve the prior independent review outcomes. [Task 3 report](../task3-report.md) · [Task 3 evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task3-evidence.json) · [Progress](../PROGRESS.md)

No honeypot source changes were needed for the supported lifecycle reviewed in Task 4. The independent reviewer found several issues in the experiment harness. The scorer now requires direct evidence of each applied fault, matches external requests and TANNER events by slot ID and context, checks incompatible validators, reconciles each run against the planned series, and records the host-to-VM clock offset for resource sampling. The live supervisor restarts SNARE with SIGTERM. This checks persisted-state recovery after termination. The SNARE cancellation tests separately exercise its graceful worker cleanup.

## Conditions and comparability

| Cell | Source | Capabilities tested |
| --- | --- | --- |
| A | `92f73e302f0f5032796782504ffbf9ce5df1ec8f` | Shared generalisation and common HTTP traffic |
| B | `6cdfdcdfd754ba85ec9306c9e685d201567cb721` | HTTP response fidelity and captured query/conditional behavior |
| C | `2cb6c676bdc1535b5e0f4e8c5745eb0acb1b0d64` | Original automatic refresh and path-only polling |
| D | `8c9c52ddc35ab7d927da2cbf09a3f211481697e1` | Combined HTTP fidelity, path and query refresh |

The A/B/C image build replaces the SNARE package and launcher in the shared Task 3 base with Git archive content from each condition. D uses the existing Task 3 image. Python dependencies matched between cells, TANNER `232a6fa1e8fd7ad35317337e15bcf119624db4d5` and Redis were held fixed, and each project was isolated on an internal Docker network. Source mismatches and incorrect running images or profile hashes block archive acceptance. The common profile disables refresh and uses identical resources, visitor traffic and allocations. Comparisons involving C/D path-only polling and D-only query refresh are separate. A and B have no worker; A and C do not support B/D's exact query or conditional replay capabilities. Historical deployment configurations A/B/C are distinct from these four source cells.

The original SNARE, original TANNER and OpenCanary checkpoints remain `b17fdfe7c2ba3ac540548763d73fc475cfc185c4`, `3bc9ae2831db2d7e9c3aa3fb98b3b3a6fc73b18c` and `dedc8e37305d0bc412edbdd9e2bcbd79788a080f`. Historical SHA-256 lab `662ac40f7d85bb17c228d8330662b5a9a28f5e73a32ef63f2e6b5cf8edbae29b`, refresh SHA-256 lab `1611631137ca5a3fd794bb9952dd3b3b665d79bb18e94250346f7377e2b6cde0`, and the separately pinned fingerprintability revision `a4f636827c1e0a48e10dab7fd75caa50325a4cfabd9d1a91efbd97622260e6de` were verified against the local repositories. [Protocol](protocol.md)

## Live functional validation

Project `task4-9b78a3d25a95` collected all 834 planned HTTP responses and matched all 834 to TANNER events. No planned slot was missing, no duplicate event was observed, and the outbox drained to zero. The query fixture changed one variant, then two variants, then only response language metadata. The visible generations advanced from 2 through 6 while the publication edition stayed at one. Requests selected the exact encoded targets and retained non-refreshed captured responses. Matching query GET and HEAD received bodyless 304 responses. An incompatible variant validator received 200. An optional variant returned a no-store 404 while absent and reappeared after recovery. Unknown queries followed the profile's default without adding origin targets.

The sensor retained revision 5 and generation 6 through a required 503, truncated origin body, timeout, inconsistent revision, and restart while the entire origin listener was unreachable. All five faults were independently observed. Recovery advanced to revision 10 and generation 7. A simultaneous path-only publication advanced revision 11, generation 8 and application edition two. During the concurrent waves, status, body hash, content language, media type, validator, selected identity and TANNER context agreed with an allowed complete snapshot. The fixture establishes per-response consistency. Concurrent requests near activation can observe different valid generations.

The separate visitor-state project `task4-c2b29291d42f` correlated 22/22 planned HTTP responses with TANNER. Two visitors initially saved edition one. After publication the second visitor saved edition two, the first returning visitor still read edition one, and the second still read edition two. The fresh visitor received a distinct session and began with an empty reading list. The outbox drained.

With a configured 1.5-second polling interval, the observed first correct affected response arrived 0.53–1.90 seconds after the origin controls changed across the six successful transitions. This interval includes control timing relative to the poll cycle and the approximately 210 ms spacing between observation waves. Trace milestones separate first origin traffic, preparation completion, SQLite completion, activation and the first correct external response. The first origin request can precede the successful poll when a request crosses a revision boundary. The first run collected 802/802 rows but was unsuitable for acceptance. Its 10.5-second origin delay sometimes completed within the rounded aiohttp deadline. The corrected schedule delayed the first response 13 seconds and returned 503 on further requests within that fault window. Both directories were retained.

## Common end-to-end performance

The pilot covered 12, 36 and 60 offered requests/s. D completed its initial pilot. A aborted during warm-up before its first timed phase and was archived as incomplete. The repeated pilot archived every warm-up observation and both cells completed all 324 timed requests. The main series used 12 and 60 offered requests/s to span the pilot range. It completed all 20 independent projects, five per cell and rate, and correctly completed all 7,200 timed requests. It recorded zero incorrect HTTP responses, timeouts or transport failures. The table shows medians across the five run-level results. The range is the minimum and maximum of run-level median HTTP latency.

| Cell | Offered req/s | Median HTTP ms (range) | p95 ms | p99 ms | Correct req/s | Stack CPU % of one core | Stack working set MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 12 | 7.95 (7.14–9.91) | 12.33 | — | 12.00 | 60.88 | 101.48 |
| B | 12 | 7.61 (7.07–8.09) | 10.81 | — | 12.00 | 54.64 | 101.49 |
| C | 12 | 7.68 (7.23–7.88) | 11.44 | — | 12.00 | 54.73 | 103.59 |
| D | 12 | 7.92 (7.04–8.44) | 10.82 | — | 12.00 | 51.20 | 106.86 |
| A | 60 | 7.68 (6.16–89.74) | 35.18 | 94.59 | 59.97 | 93.12 | 101.40 |
| B | 60 | 6.42 (6.25–61.74) | 20.62 | 32.31 | 60.00 | 83.59 | 103.69 |
| C | 60 | 9.29 (6.12–75.07) | 46.70 | 75.81 | 59.25 | 95.41 | 102.59 |
| D | 60 | 6.65 (6.23–7.80) | 95.00 | 136.26 | 60.00 | 88.43 | 105.22 |

At 60/s, D's median HTTP latency was 1.03 ms below A's, while D's p95 and p99 were 59.82 ms and 41.67 ms higher in these repetitions. All four cells maintained correct throughput close to the offered rates, with variable tail delays. The D/A median working-set difference at 60/s was 3.82 MiB. The benchmark provides no universal acceptable threshold or production capacity claim. p99 is omitted at 12/s because each repetition has 60 timed samples. Per-run summaries report CPU, memory, queue delay, HTTP latency, and scheduled completion separately; the throughput denominator includes measurement overrun. [Latency plot](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task4/latency.svg) · [Throughput plot](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task4/throughput.svg)

Within the counterbalanced blocks, the median D-minus-A difference in median HTTP latency was −0.15 ms at 12/s and −0.29 ms at 60/s. At 60/s the same paired differences were −0.99 ms for B and +0.21 ms for C. These estimates and the table use different summaries of the same repetitions. The measured center and tail tell different stories, and five repetitions give limited precision for a general performance claim.

The Windows host exposed eight logical CPUs and reported an Intel Core i7-11370H; physical memory access through CIM was unavailable. The Docker VM reported eight CPUs and 8,166,535,168 memory bytes. Service CPU and memory allocations are recorded in each inspected container. Docker working set and CPU are coarse sampled metrics; their phase attribution uses the recorded host-to-VM clock offset where available.

Across each cell's five short pre-load windows, median sampled stack CPU was 48.16%, 46.61%, 50.95% and 46.34% of one core for A, B, C and D. The median of each run's observed peak working set in those windows was 103.35, 111.72, 107.83 and 101.28 MiB, respectively. These four-second windows follow fresh container startup and include active health probes, so the numbers describe that pre-load configuration.

## Frozen and historical regressions

| Validation | Verified result |
| --- | --- |
| Frozen SNARE test discovery | 119 passed and four existing skips |
| Independently executed SNARE groups | 13 passed |
| Pinned lab suites | 56 passed across historical fingerprintability, historical lab and refresh lab |
| Supplemental offline and expiry | Seven planned slots completed with the origin stopped and a deterministic expired session check |
| Historical clone | All 49 slots collected; zero changed matched outcomes |
| Historical publication | All 22 slots collected; zero changed matched outcomes, and no pending outbox events |
| Historical deployment A/B/C | All 480 slots collected; zero changes across 280 comparison outcomes |

The three new historical directories are `response-clone-0ed8159c2f0b`, `targeted-profile-xu08bdei` and `observation-http-b9h8l1jz`. Their material provenance checks passed. The previous archives remain the reference. The historical comparison checked matching observation keys, completion, representation fields and outcomes. The [pinned archive](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md) preserves independent group output and exact commands in the Task 4 regression logs.

## Resource scaling and refresh-capability workloads

The scaling series completed 10/10 independent projects and all 600 timed requests at 12/s. The table shows medians of the two run-level measurements for each setting. Payload bytes are the sum of prepared bodies in SQLite. File size is the observed refresh database on disk. Poll time spans a completed cycle, including origin I/O. The origin rate uses the span between the first and last observed origin requests.

| Cell and target set | Prepared bytes | SQLite KiB | Median poll ms | Median persist ms | Origin req/s | Median HTTP ms | Peak sampled stack MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C, 3 path targets, 16 KiB binary | 16,510 | 32 | 28.04 | 9.30 | 2.08 | 7.57 | 102.35 |
| D, 3 path targets, 16 KiB binary | 16,510 | 32 | 29.11 | 6.62 | 2.08 | 7.58 | 111.94 |
| D, 11 path targets, 16 KiB binaries | 147,582 | 172 | 121.76 | 7.59 | 7.19 | 7.44 | 109.40 |
| D, 11 path targets, 64 KiB binaries | 589,950 | 604 | 123.32 | 12.38 | 7.21 | 7.33 | 109.66 |
| D, 7 targets including 4 queries | 16,607 | 40 | 93.05 | 7.26 | 4.71 | 7.86 | 101.69 |

Under the matched three-target profile, C and D had similar poll and HTTP medians. Moving from three to eleven targets in D coincided with more origin requests, longer polls and a larger database. At eleven targets, increasing binary size increased stored payload and median persistence time while the measured poll medians remained close. Most healthy origin responses were 304. The D query set includes a private resource fetched unconditionally, which adds origin responses even during steady state. Docker working set moved within a relatively narrow range for these payload sizes and windows. Brief memory spikes and longer-term growth remain unmeasured. [Scaling plot](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task4/scaling.svg)

The C/D path-only capability runs each completed 240/240 expected HTTP responses, 60 in each of the steady, publication, required-503 and recovery phases. TANNER recorded all 480. Both retained the last valid representation during the injected failure and converged after recovery. C's phase medians ranged from 7.53 to 7.90 ms and D's from 7.20 to 7.78 ms. Each cell has one run for this scenario.

The D-only conditional workload completed all 360 timed requests and both validator seed probes, with 362 TANNER matches. Its timed responses included 206 expected 200s, 50 redirects and 104 bodyless 304s. At 12/s its median and p95 were 7.67 and 16.78 ms. At 60/s they were 11.20 and 53.80 ms. This workload exercises exact query ordering, independent validators, cross-variant conditional reads and clone fallback. Its request mix differs from the common A/B/C/D workload.

## Evidence and completeness

The [pinned archive](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md) preserves the raw Task 4 files and historical runs listed above. Main performance is `performance-series-110afbc3`, scaling is `scaling-series-5163d0f2` and capability timing is `capabilities-series-5ab906d0`. The two earlier attempts that failed acceptance remain in the processed record. The resumed scorer verifies each response against the predeclared expectation, requires all timing windows and planned counts, checks delivery finalisation, and excludes duplicate projects and series metadata mismatches. Seven scorer tests cover these guards, including missing timing windows and changed response expectations. [Processed results](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task4/results.json) · [Source and image provenance](provenance.json)

## Limits relevant to final evaluation

Configured bare trailing query delimiters and managed visitor Last-Modified remain unsupported. Unknown queries retain the existing fallback policy, while only enumerated resource targets can trigger periodic origin requests. Refresh accepts the existing limited origin status set and reproduces the configured representations. Third-party resources still share a path-based capture namespace. Separate source origins with identical targets may require separate fixtures when comparing capture. The candidate byte budget bounds prepared payloads. Process RSS and some temporary copies are outside that budget. Activation is atomic per request. Multi-request transactions and recovery from arbitrary crashes and storage failures remain outside the experiment.

Historical and live observations test fidelity and state correctness. The final research evaluation will measure detector effectiveness. Synthetic workloads, limited fixture sizes, Docker Desktop sampling and short repetitions constrain the performance results to the tested environment. Existing detector mechanisms may remain effective. [Proposed final evaluation](research-plan.md)

## Reproduction

Run the following from the integration checkout with the established pinned sibling repositories and the Task 3 images. Use a fresh output directory to avoid mixing repetitions. The tool archives its exact plan, isolated Compose configuration, build identities, raw HTTP and origin logs, storage sizes, resource samples and deployment logs. It removes its own containers, networks and event volume. Run the performance series separately from any other Docker test suite.

```powershell
python docs/refresh-integration/verify-image-tree.py fidelity-integration3-extended-app
python docs/refresh-integration/task4/run.py prepare ../task4-runs
python docs/refresh-integration/task4/run.py lifecycle ../task4-runs
python docs/refresh-integration/task4/run.py pilot ../task4-runs --rates 12 36 60 --seconds 3
python docs/refresh-integration/task4/run.py performance ../task4-runs --repeats 5 --rates 12 60 --seconds 5
python docs/refresh-integration/task4/run.py sessions ../task4-runs
python docs/refresh-integration/task4/run.py scaling ../task4-runs --repeats 2 --rates 12 --seconds 5
python docs/refresh-integration/task4/run.py capabilities ../task4-runs --rates 12 60 --seconds 5
python docs/refresh-integration/task4/regressions.py ../task4-runs
python -m unittest discover -s docs/refresh-integration/task4 -p test_summarize.py
```

For a locally rebuilt base image, supply `prepare --baseline-provenance docs/refresh-integration/task4/provenance.json`. This explicitly records the new image identity and requires the recorded dependencies and pinned source contents to match. Use the archived paths from `regressions/progress.json` with `historical.py --help` to recreate `historical-comparison.json`. Use `summarize.py <archive> <output> --with-regressions` to regenerate the combined results. Use `plot.py <results> <destination>` to regenerate the SVG figures with Matplotlib. The historical comparison uses the Task 3 archives as the reference and writes a new result.
