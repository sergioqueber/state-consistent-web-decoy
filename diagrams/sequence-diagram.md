```mermaid

sequenceDiagram
    participant R as Experiment runner
    participant C as Behavioural client
    participant G as Genuine documentation sites
    participant H as Honeypot deployments

    rect rgb(236, 244, 252)
        Note over R,H: 1. Before publication
        C->>G: Read homepage and current release notes
        G-->>C: Edition 1 and link to edition 1
        C->>H: Read the same pages
        H-->>C: Edition 1 and link to edition 1
        Note right of C: Save each site's edition-1 URL
    end

    rect rgb(236, 247, 239)
        Note over R,H: 2. After publication
        R->>G: Publish edition 2 via the internal endpoint
        C->>G: Read current pages and revisit saved URL
        G-->>C: Current pages: edition 2 · Saved URL: edition 1
        C->>H: Read current pages and revisit saved URL
        H-->>C: Current pages: edition 1 · Saved URL: edition 1
    end

    rect rgb(245, 241, 252)
        Note over R,H: 3. After restart
        R->>G: Restart web application processes
        R->>H: Restart web application processes
        C->>G: Repeat current and historical reads
        G-->>C: Current pages: edition 2 · Saved URL: edition 1
        C->>H: Repeat current and historical reads
        H-->>C: Current pages: edition 1 · Saved URL: edition 1
    end