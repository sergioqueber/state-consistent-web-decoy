# State-consistent web decoy

A local publication experiment with one reference documentation site and three decoy policies. Install Docker with Compose v2 and start the Docker engine. The first run downloads images and Python dependencies. From the checkout run:

```sh
docker compose run --rm experiment
```

Look in the printed `results/seed-*/` directory for `trace.jsonl` (one pair of page observations per line) and `summary.json` (counts and rates by site). Each run resets the four sites and creates a new results directory. To compare seeds, use `SEED=123 docker compose run --rm experiment`. To stop the lab, run `docker compose down`. After editing Python or templates, run `docker compose build` before rerunning. The image build runs the unit tests.

## How to read the experiment

Each condition has the same nginx configuration, Flask routes, content, and templates. Each session reads the homepage and release notes once. The runner records 12 sessions in each of three phases: edition 1, after publishing edition 2, and after stopping and starting the actual Flask process. An internal supervisor performs the restart. The network has no published ports. SQLite and the reference edition file survive the process restart in container-local memory-backed storage.

The reference site publishes by replacing an edition file. Static always returns edition 1. Randomized independently selects either edition per page and restarts its seeded sequence on process restart. Stateful commits the active edition to SQLite. Public content changes on both pages when the active edition changes.

Disagreement is the fraction of sessions in which the pages show different editions. Staleness is the fraction of individual pages still showing edition 1 across the two post-publication phases. For reference and stateful, expect zero for both. For static, expect zero disagreement and 100% staleness. Randomized results depend on the seed. These measures describe consistency and freshness within this scenario.

## Trying a new policy

Work on a Git branch. Add a policy with `read()` and `publish()` in `lab/policies.py` and register its factory. Add an app and matching nginx service in Compose following the stateful pair, include the edge service in the experiment dependencies, and add its name to `SITES` in `lab/experiment.py`. Add a lifecycle test in `tests/test_lab.py`. Rebuild, run the experiment, and open a pull request with the observed results. Generated traces and databases are ignored by Git.
