```mermaid

---
config:
  theme: base
  themeVariables:
    fontFamily: 'Arial, sans-serif'
    fontSize: '16px'
    primaryColor: '#eaf2fa'
    primaryTextColor: '#14283e'
    primaryBorderColor: '#47759e'
    lineColor: '#506578'
    clusterBkg: '#f6f9fc'
    clusterBorder: '#9ab1c5'
  flowchart:
    curve: stepAfter
    nodeSpacing: 25
    rankSpacing: 48
---
flowchart TB
    RUN("Experiment runner<br/>Publication and restart schedule")
    PY("Python behavioural client")
    DET("Nuclei and Honeydet")

    RUN --> PY
    RUN --> DET

    subgraph LAB["Internal Docker networks · Publication testbed"]
        direction TB
        ROUTE{"HTTP request path"}
        A("A · Dedicated nginx proxy per site")
        B("B · Direct application endpoints")
        ROUTE --> A
        ROUTE --> B

        SITES["Same five web applications in A and B"]
        A --> SITES
        B --> SITES

        FL("Flask / Waitress<br/>Genuine control")
        AI("aiohttp<br/>Genuine control")
        OC("OpenCanary<br/>HTTP baseline")
        SS("Stock SNARE")
        ES("Extended SNARE deployment")

        SITES --> FL
        SITES --> AI
        SITES --> OC
        SITES --> SS
        SITES --> ES

        SS <--> ST("Stock TANNER")
        ES <--> ET("Extended TANNER")
        ST <--> SR[("Redis")]
        ET <--> ER[("Redis")]
        ST -.-> SL[("Stock event log")]
        ET -.-> EL[("Extended event log")]
    end

    PY --> ROUTE
    DET --> ROUTE

    PY -. "Tracked request IDs" .-> JOIN("Telemetry reconciliation")
    SL -.-> JOIN
    EL -.-> JOIN

    PY -->|"HTTP observations"| RES[("Archived results")]
    DET -->|"Detector outputs"| RES
    JOIN -->|"Request-to-event records"| RES

    classDef control fill:#eaf4ed,stroke:#518569,color:#173b29
    classDef decoy fill:#eaf2fa,stroke:#47759e,color:#14283e
    classDef record fill:#f1eef8,stroke:#796999,color:#392f50
    class FL,AI control
    class OC,SS,ES,ST,ET decoy
    class SL,EL,JOIN,RES record