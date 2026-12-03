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
- **Follow-up:** We labeled Explorer source markers and the Agent analysis overlay as separate map layers, and added browser regression checks for overlay behavior and Explorer totals. This makes the two scopes visible to users, but the fixture-based browser checks do not establish live Agent count-to-map parity for every query. A real-data, live-model end-to-end check remains an open validation step.

