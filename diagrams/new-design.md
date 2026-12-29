
```mermaid

flowchart TB
    subgraph Extended["B. Extended SNARE and TANNER"]
        direction TB
        E1["HTTP request"] --> E2["SNARE resolves route, method and edition"]
        P["Application profile"] --> E2
        E2 -->|"Prepared page, session action or route error"| E4["SNARE commits visitor state and observation"]
        E2 -->|"Declared decision route"| E3["TANNER policy and registered handler"]
        P --> E3
        E3 -->|"Structured decision"| E4
        E4 --> E5["HTTP response"]
        E4 -.->|"Queued observation"| E6["Background sender"]
        E6 --> E7["TANNER classification and reporting"]
        E7 -.->|"Event acknowledgement"| E6
    end