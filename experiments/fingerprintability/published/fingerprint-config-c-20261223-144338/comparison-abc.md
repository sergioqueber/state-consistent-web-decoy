# Fingerprintability across three configurations

Cells show before publication / after publication / after restart. M = match, – = completed without a match, F = failed, N/A = no publication phase.

## A — nginx proxy

| Tool and signature | reference | aiohttp | snare | extended | opencanary |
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

## B — direct, same applications

| Tool and signature | reference | aiohttp | snare | extended | opencanary |
|---|---|---|---|---|---|
| Honeydet 15 | F / F / F | – / – / – | – / – / – | – / – / – | F / F / F |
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

## C — direct, stock fixtures and default skin

| Tool and signature | nginx-control | apache-control | snare | extended | opencanary |
|---|---|---|---|---|---|
| Honeydet 15 | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – | F / N/A / F |
| Honeydet 430 | – / N/A / – | – / N/A / – | M / N/A / M | M / N/A / M | – / N/A / – |
| Honeydet 431 | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – |
| Honeydet 437 | – / N/A / – | – / N/A / – | M / N/A / M | M / N/A / M | – / N/A / – |
| Honeydet 438 | – / N/A / – | – / N/A / – | M / N/A / M | M / N/A / M | – / N/A / – |
| Honeydet 60 | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – | M / N/A / M |
| Nuclei lab-identical-missing-path-bodies | – / N/A / – | M / N/A / M | M / N/A / M | M / N/A / M | – / N/A / – |
| Nuclei lab-options-replays-homepage | – / N/A / – | – / N/A / – | M / N/A / M | M / N/A / M | – / N/A / – |
| Nuclei lab-session-cookie-replay | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – |
| Nuclei opencanary-lab-http-redirect | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – | M / N/A / M |
| Nuclei snare-honeypot-detection | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – | – / N/A / – |
| Nuclei snare-lab-session-cookie | – / N/A / – | – / N/A / – | M / N/A / M | M / N/A / M | – / N/A / – |
