# San Diego CityLens M3 Report

DSC 200 | December 3, 2026
Jiaqi Wang, Harry Qian, Yufei Ma, Wenli Wei

## Overview and Requirements Fulfillment

SanDiego CityLens combines an interactive public-data Explorer with a location-aware AI Agent. Users can explore San Diego service requests and traffic collisions through maps, filters, statistical summaries, and natural-language queries. 

The project separates database, backend, frontend, and testing components, using FastAPI and PostgreSQL/PostGIS. Classification rules are maintained in an external CSV mapping file, so they can be updated without modifying the core algorithms.

Our project is considered “done” due to the following reasons. First, the repository includes dependency specifications, environment configurations, and setup instructions for easy installation. Second, automated CI workflows verified the application, with 719 tests passing. Finally, all supporting evidence, including test results and scaling benchmarks, is available in the `criterion/` directory for independent review.

The source code, setup instructions, and verification procedures are available in the [GitHub Repository Main Branch](https://github.com/JiaqiWang426/SanDiego_CityLens) and [README.md](../README.md).
## Specification Validation

Since the M2, we replaced the Explorer's separate SQLite pipeline, integrated the Explorer and Agent into a unified FastAPI application backed by PostgreSQL/PostGIS,. This integration allows both components to share a common database and reduces the risk of inconsistent results. 

For requirements defined in M2, based on midterm feedback, we refined them with P0/P1 priorities, measurable acceptance criteria, and concrete test cases. Our validation covers hierarchical classification, Explorer filtering and visualization, AI Agent behavior, data integrity, reproducibility, and maintainability. Each requirement is linked to its implementation status, verification method. Please see [SPEC_VALIDATION.md](./SPEC_VALIDATION.md) for more details. 

## Testing and Verification

See our details test commands, results in the [TESTING.md](./TESTING.md).

**AI Agent Verification**: The Agent uses GPT-5.4 mini for natural-language parsing and deterministic database tools for calculations. Every response is backed by structured JSON evidence (sources, tool calls, parameters). All 50/50 evaluated numerical queries matched independently constructed SQL, and semantic reviews confirmed correct intent interpretation.

**Map Explorer and classification**: After removing duplications, there are 303,225 unique service requests (31,667 fall within the Explorer's 2026 District 1 scope). For classification checks, we found zero mismatches against Python reference rules. We also recorded 75 passing assertions covering SQL comparisons and consistency checks. In the final validation round, we further performed independent SQL checks to confirm three specific results: 861 (March Parking), 17 (Jan Park graffiti), and 5 (La Jolla subset). These results support the accuracy of the tested aggregations, although agreement with the classification rules does not guarantee that every category label is semantically correct.

**Geocoding Verification**: Because traffic collision records generally contain approximate addresses rather than exact coordinates, we checked whether the locations were geographically reasonable rather than whether they matched the exact crash locations. In 160 historical records, we checked whether the geocoded locations were consistent with street names, address ranges, and independent SanGIS road geometries. 

**Automated Testing and CI**: Our test suite covers classification rules, API filtering, invalid inputs, independent reference calculations, and selected browser interactions. A successful GitHub Actions run on December 3, 2026, including 719 passing Agent/Explorer tests and 252 passing independent verification tests, and 3 passing Node test files. The CI workflow also tested the application using an isolated PostGIS database and the full source CSV in browser-based acceptance tests. Earlier test runs covered different scopes and are reported separately rather than combined into one total.

## Scaling and performance

Detailed benchmark results and reproduction instructions are available in the [SCALING.md](./SCALING.md).

We evaluated system performance in this final evaluation. Sing real-data subsets range from 1,000 to 303,225 unique service requests, with 78,494 collision records at full scale. At full scale, the P95 latencies for dashboard filtering, statistical aggregation, and map queries were 289.90 ms, 374.26 ms, and 194.16 ms, respectively. The live Agent’s P95 latency was 6.64 seconds.

7/8 performance targets were met. The spatial-tool P95 latency was 553.94 ms, exceeding the 500 ms target by 10.8%. Profiling identified repeated dataset-metadata scans as the main bottleneck, and caching is a proposed next step. API timings exclude network and browser-rendering overhead.

## Design Trade-offs and Limitations

**AI Agent - Flexibility vs. Reliability**: Allowing the Agent to generate responses freely improves flexibility but increases the risk of hallucinations. Our initial approach used deterministic templates, where the LLM could only arrange verified claims using predefined structures. However, these templates often included excessive technical details, such as query parameters, evidence identifiers, and data limitations, making responses difficult to understand. We therefore introduced a dedicated presentation layer that generates summaries and comparison tables from verified evidence while keeping detailed records accessible. This improves readability without relying on unrestricted numerical generation.

**Map Explorer - Detail vs. Responsiveness**: Displaying every matching request can reduce map performance. To fix this, the map shows individual points for ≤700 visible matches and spatial clustering above that threshold. Users can pan the map to explore different areas. However, panning only changes the map view; users must click `Apply to Explore` to update the analytical results. This design prevents background statistics from silently updating while the user is just exploring the map. 

**Limitations**: CityLens relies on an incomplete historical snapshot, so reported requests do not represent every neighborhood issue. Classification consistency does not guarantee the semantic accuracy of every category. Traffic collision coordinates are approximate, and records without usable locations are excluded from spatial calculations. Although deterministic tools improve numerical reliability, the Agent may still misinterpret complex questions. Finally, the performance results come from a single benchmark environment and do not establish concurrent-user capacity.

## AI-Assisted Development

We used AI coding assistants to support implementation, debugging, testing, and documentation. We reviewed all changes and verified important outputs through automated tests and independent calculations. Our [AGENT_USE_LOG.md](./AGENT_USE_LOG.md) documents the tools we used, their contributions, and specific errors we identified and addressed during development.




