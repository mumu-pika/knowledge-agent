# Enterprise QA domain Harness

## First release scope

Employees log in to the web or desktop client and ask questions over previously approved enterprise documents. Document body, version, publication state, group membership, and grants are already in PostgreSQL. A tenant specific index job reads published versions and writes chunk vectors to a self hosted Qdrant service. A configured general LLM handles routing and answer drafting; a separate private embedding model handles indexing and retrieval. The example configuration uses an online LLM, in which case questions and authorized evidence excerpts leave the enterprise environment. A private LLM can be configured instead; see [environment configuration](../operations/environment.md).

The document intake and administration system remains a later module. It can write `documents`, `document_versions`, and `document_grants`, then trigger indexing after approval. The QA service does not trust any client supplied user ID, group, knowledge scope, citation, or run policy.

## Runtime flow

```mermaid
flowchart LR
    W[Next.js web] --> API[FastAPI]
    D[Tauri desktop] --> API
    API --> Auth[Authentication and conversation ownership]
    Auth --> H[Domain Harness]
    H --> P[LLM planning]
    P -->|simple| R[Authorized search]
    P -->|compare| A[Bounded LangChain Agent]
    A --> R
    P -->|clarify| C[Clarification result]
    R --> Q[Qdrant candidate vectors]
    Q --> ACL[PostgreSQL version and ACL recheck]
    ACL --> G[LLM answer draft]
    G --> V[Citation and ACL validation]
    V --> API
    API --> PG[(PostgreSQL audit and conversations)]
```

LangGraph defines the server permitted steps and branches. The LLM chooses a route and search terms within the contract. The LangChain Agent can call only `search_knowledge`, up to the server search budget, on the comparison route. Tool scope, user identity, ACL, deadlines, and final citation validation remain in application code outside the model's control. Qdrant only proposes candidate chunks; PostgreSQL is authoritative for version and permission state.

## Data and security rules

- Each user and document has a tenant ID. Membership and grants are checked in PostgreSQL; current published version is required for both retrieval and source opening.
- Web uses a short lived HTTP only, same site cookie plus CSRF token. Desktop uses a short lived bearer token held in memory, sent through Tauri HTTP with a fixed origin scope.
- The API persists run status and stage names with elapsed time, search count, and validated citation IDs. It does not place full retrieved document text into run step details.
- Reading a past assistant message checks its cited chunks again. If a cited document was withdrawn or access was revoked, the API redacts that answer and its citation list.
- The LLM never receives database credentials. Its answer is a draft until server validation checks that cited chunk IDs were retrieved during this run and remain authorized.
- API, PostgreSQL, Qdrant, and both model services are deployed on enterprise controlled infrastructure. The desktop and web clients call only the API.

## Next extensions

An administration and smart document processing module can add upload, parsing, review, publishing, withdrawal, and reindex triggers around the existing document/version/ACL tables. SSO can replace the local password verifier behind `Principal`. A background queue can handle large indexing jobs. The evaluation runner compares baseline RAG, bounded Agent, and full Harness using the same document snapshot and model configuration for a MEM research case.
