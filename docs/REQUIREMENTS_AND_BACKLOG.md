# Requirements & Agile Backlog

## Stakeholders
| Stakeholder | Needs |
|---|---|
| President / VP | Semester KPIs, goal tracking, a report for the advisor and partners |
| Drive coordinators | Who is eligible for the next drive, booking, close-out |
| Outreach chair | Contact lists for consenting, eligible donors |
| Faculty advisor | Assurance that personal data is protected |
| Partner blood center | Units, attendance and deferral trends per drive |

## Stakeholder interview guide (use with club leadership)
1. Walk me through how you prepare for a drive today. What do you look up, and where?
2. How do you decide who to contact? How do you know someone is eligible?
3. What do you report at the end of the semester, to whom, and how long does it take?
4. Which numbers do you get asked about most often?
5. Who should be able to see donor names and emails? Who shouldn't?
6. What goes wrong most often (double bookings, contacting ineligible donors, lost sign-in sheets)?
7. What would "done" look like for you by the end of the semester?

## Functional requirements
| ID | Requirement | Implemented in |
|---|---|---|
| FR1 | Store donors, drives, appointments, donations, deferrals and external donations | `db/schema.sql` |
| FR2 | Compute each donor's eligibility status and next eligible date | `queries.ELIGIBILITY_SQL` |
| FR3 | Block bookings for ineligible donors and duplicate bookings | `ops.book_appointment` |
| FR4 | Show term KPIs: units, drives, goal %, show rate, deferral rate, unique, first-time and repeat donors | Overview page |
| FR5 | Generate outreach lists of consenting donors eligible by a date | Eligibility page |
| FR6 | One-click term report shareable with non-officers | Reports page |
| FR7 | Record drive outcomes and update eligibility immediately | Data entry page |

## Non-functional requirements
| ID | Requirement |
|---|---|
| NFR1 | PII stored separately, visible only to authorized roles, every access logged with a purpose |
| NFR2 | Schema in 3NF; rules as data so non-developers can update them |
| NFR3 | Dashboard loads in under 2 s for 500–5,000 donors |
| NFR4 | Runs on free tooling (SQLite + Streamlit), so it's easy to hand over between officer cohorts |
| NFR5 | Documented for non-technical users (user guide) and maintainers (data dictionary) |

## User stories
| # | As a… | I want… | So that… | Pts |
|---|---|---|---|---|
| US1 | coordinator | to see who is eligible for the next drive | I only invite donors who can give | 5 |
| US2 | coordinator | booking to reject ineligible donors | we avoid wasted slots and turned-away donors | 3 |
| US3 | outreach chair | a contact export of consenting, eligible donors | reminder emails go to the right people | 3 |
| US4 | president | semester KPIs on one screen | I can answer leadership questions immediately | 5 |
| US5 | president | a one-click report | the end-of-term report takes minutes, not hours | 3 |
| US6 | advisor | PII restricted and audited | the club complies with data-privacy expectations | 5 |
| US7 | coordinator | to record outcomes after a drive | eligibility and KPIs stay current | 3 |
| US8 | admin | to erase a donor's data on request | we honour deletion requests without breaking KPIs | 2 |
| US9 | officer | rules stored as data | updates don't need a programmer | 2 |

## Sprint plan (2-week sprints)
| Sprint | Goal | Stories / tasks |
|---|---|---|
| 0 | Discovery | Stakeholder interviews, current-process walkthrough, requirements sign-off |
| 1 | Data foundation | ERD, 3NF schema, reference data, migration of existing sign-in sheets, PII policy draft |
| 2 | Eligibility & booking | US1, US2, US9, eligibility tests |
| 3 | Dashboard v1 | US4, US7, role-based login, US6 |
| 4 | Outreach & reporting | US3, US5, US8, user guide |
| 5 | Hardening & handover | Usability test with officers, fixes, data dictionary, officer-transition checklist |

## Definition of done
- Code merged with passing tests (`pytest`)
- No PII in any view, report or non-contact export (automated test)
- User guide updated for any change officers will see
- Demoed to at least one stakeholder at sprint review
