Phase order is before publication / after publication / after restart.
M = match, – = completed without a match, F = failed, P = replay prerequisite absent.

| Tool and rule | Flask | aiohttp | Original SNARE | Extended SNARE | OpenCanary |
|---|---|---|---|---|---|
| Honeydet 15 | – / – / – | – / – / – | – / – / – | – / – / – | – / – / – |
| Honeydet 430 | – / – / – | – / – / – | M / M / M | M / M / M | – / – / – |
| Honeydet 431 | – / – / – | – / – / – | – / – / – | – / – / – | – / – / – |
| Honeydet 437 | – / – / – | – / – / – | – / – / – | – / – / – | – / – / – |
| Honeydet 438 | – / – / – | – / – / – | – / – / – | – / – / – | – / – / – |
| Honeydet 60 | – / – / – | – / – / – | – / – / – | – / – / – | – / – / – |
| Nuclei lab-identical-missing-path-bodies | M / M / M | M / M / M | M / M / M | M / M / M | M / M / M |
| Nuclei lab-options-replays-homepage | – / – / – | – / – / – | M / M / M | M / M / M | – / – / – |
| Nuclei lab-session-cookie-replay | – / – / – | – / – / – | – / – / – | – / – / – | – / – / – |
| Nuclei opencanary-lab-http-redirect | – / – / – | – / – / – | – / – / – | – / – / – | M / M / M |
| Nuclei snare-honeypot-detection | – / – / – | – / – / – | – / – / – | – / – / – | – / – / – |
| Nuclei snare-lab-session-cookie | – / – / – | – / – / – | M / M / M | M / M / M | – / – / – |

Direct backend diagnostic, before publication only.

| Honeydet | Flask | aiohttp | Original SNARE | Extended SNARE | OpenCanary |
|---|---|---|---|---|---|
| 15 | F | – | – | – | F |
| 430 | – | – | M | M | – |
| 431 | – | – | – | – | – |
| 437 | – | – | – | – | – |
| 438 | – | – | – | – | – |
| 60 | – | – | – | – | – |

| Nuclei | Flask | aiohttp | Original SNARE | Extended SNARE | OpenCanary |
|---|---|---|---|---|---|
| lab-identical-missing-path-bodies | M | M | M | M | M |
| lab-options-replays-homepage | – | – | M | M | – |
| lab-session-cookie-replay | – | – | – | – | – |
| opencanary-lab-http-redirect | – | – | – | – | M |
| snare-honeypot-detection | – | – | – | – | – |
| snare-lab-session-cookie | – | – | M | M | – |
