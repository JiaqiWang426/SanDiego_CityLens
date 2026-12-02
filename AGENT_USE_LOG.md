# Agent-Use Log

**Project:** San Diego CityLens  
**Milestone:** M3 — Final Repository and Report

## 1. Tools and purposes

| Tool | How it was used |
| --- | --- |
| ChatGPT | Discussed system architecture, database design, geocoding strategies, agent behavior, debugging approaches, and validation methods; assisted with technical documentation. |
| AI coding agent | Assisted with implementation and refactoring, repository-level code review, debugging, test development, and auditing the implementation against project requirements. |
| OpenAI API | Powered the application's natural-language agent, which interprets user queries and invokes backend tools for location resolution and statistical analysis. This is a runtime project dependency rather than a development assistant. |

## 2. Examples of incorrect or incomplete agent-assisted results

### Case 1: Inconsistent map visualization and statistical results

- **Task:** Integrate natural-language spatial queries with the interactive map so that the displayed search area and reported service-request count correspond to the same query.
- **Problem:** During testing, the agent reported 17 service requests within a search radius, but the map displayed substantially more markers or clusters inside the circle. The location itself appeared correct. The visualization therefore did not provide reliable visual confirmation of the reported count.
- **How we discovered it:** We manually compared the agent's response with the map and the SQL-based count. The inconsistency was visible during end-to-end testing, even though the individual components appeared to function.
- **Follow-up:** We identified the need to align the map and statistical query scopes, including spatial boundaries, date filters, dataset selection, and aggregation behavior. The case demonstrated that validating an API response alone is insufficient; the corresponding UI state must also be checked. Final resolution should be supported by a regression test or a documented end-to-end check.

### Case 2: Incomplete location-resolution workflow

- **Task:** Support natural-language place names in addition to street addresses.
- **Problem:** A query about service requests near Bastyr University in San Diego produced a location clarification response that claimed possible Google Places matches were found, but displayed no selectable candidates and did not proceed to analysis.
- **How we discovered it:** We manually submitted a realistic place-name query and inspected the response and location-selection interface. The response described a workflow that the interface did not actually complete.
- **Follow-up:** We specified that location candidates must be surfaced to the user and that confirmed locations must be passed explicitly to the spatial analysis workflow, subject to the project's location-source constraints. This case motivated checking the complete tool-call and user-interface workflow rather than judging the generated text alone.

## 3. Independent validation and human oversight

AI-generated suggestions and code were treated as drafts rather than evidence of correctness. Our validation approach included:

- Comparing classification and aggregation results with independent pandas or SQL calculations.
- Comparing spatial query results with independently constructed SQL queries.
- Manually exercising realistic natural-language queries and inspecting their map interactions and supporting evidence.
- Reviewing changes against functional requirements, data-source constraints, and expected behavior before accepting them.

The team retained responsibility for design decisions, code review, testing, and the interpretation of results. An AI-generated explanation or audit was not considered sufficient on its own to establish that an acceptance criterion had been met.
