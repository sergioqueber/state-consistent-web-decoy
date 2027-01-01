# Publication and visitor state

SNARE resolves the route and samples the publication edition once per request. For snapshot-v1, SNARE owns visitor identity, the 75-second idle deadline and the saved edition.

```mermaid
sequenceDiagram
    participant V as Visitor
    participant S as Extended SNARE
    participant D as Sensor SQLite
    participant T as Extended TANNER
    V->>S: Save current edition 1
    S->>D: Renew visitor, save 1, append event in one transaction
    S-->>V: Saved 1 and renewed cookie
    V->>S: Read public page after 60 seconds
    S->>D: Renew same visitor and append event
    V->>S: Read selection 60 seconds later at edition 2
    S-->>V: Saved 1 and renewed cookie
    D-->>T: Worker delivers queued observations with original visitor IDs
    V->>S: Present old cookie after 75 seconds idle
    S->>D: Start new visitor with empty selection
    S-->>V: Empty selection and replacement cookie
```

The publication profile starts a visitor on the first permitted reading-list operation. Public pages, route errors and preview reads from a fresh browser produce anonymous events. Once a visitor exists, admitted requests renew the sliding cookie. Its SQLite deadline controls acceptance even when a client replays a stale cookie. Removing the expired visitor row removes its reading list. POST saves the sampled edition, GET and HEAD read the selection, and DELETE clears it. A full 10,000-event outbox or local storage failure yields 503. The transaction rolls back both the application change and the event.

TANNER reports the original visitor ID as sess_uuid and its own reporting segment as telemetry_session. Delivery retries may duplicate an observation. Replaying a historical observation has no effect on a reading list. The study waits up to 30 seconds for the outbox and records the remaining count at collection.

The lab uses local clone fallback for the permanent /releases/1 bookmark. The homepage, moving release notes, and future /releases/2 remain declared publication routes. The fallback path shares session renewal, header handling and observation recording with the declared routes.

The sensor database survives process restarts in the study container. Removing the container discards it. Upgrading a sensor from the earlier backend-owned reading-list design starts fresh visitor sessions because the old saved editions existed only in TANNER memory. Pending telemetry is retained.

The reading-list route is an extended-only capability. Use it for functional and session-isolation checks. A fair blinded comparison of this interaction needs equivalent advertised functionality on the genuine control. The existing publication workload measures site history and does not exercise this route. Report detector verdicts independently.

## Profile-authorized emulation

Both extended services mount the publication manifest. An ordinary page or reading-list request commits its observation locally. The preview route additionally requires a synchronous decision. The baseline legacy-emulator flags govern the original dispatcher. The extended preview uses its explicit profile permission for the XSS handler and emits the result as JSON text with nosniff.

```mermaid
flowchart LR
    Client --> S[SNARE route and method check]
    S -->|GET or HEAD on release-notes/preview| D[TANNER decision API]
    D --> C[Recognize fields]
    C --> P[Check route permission and input field]
    P -->|Matching text field| X[Existing XSS emulator]
    P -->|Ordinary text| R[Preview decision]
    X --> R
    R --> S
    S --> A[Resolve visitor state and commit observation]
    A --> J[Send response]
    A -.-> T[TANNER event API]
    T --> L[Record recognitions and selected emulator]
```

The preview accepts a query field named text. Its JSON representation includes the preview text, the sampled publication edition and the visitor's saved edition. A missing backend decision yields 503. Replaying a queued observation performs classification only. The publication comparison workload continues to visit the three existing study URLs. It does not exercise the preview.
