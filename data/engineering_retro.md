# Q3 Engineering Retrospective — CampusPulse (Synthetic Data)

## Completed Milestones
- Migrated authentication from legacy session cookies to short-lived JWT tokens with refresh rotation.
- Shipped v1 of the automated resume PDF export tool two weeks ahead of schedule.
- Added automated daily database backups with 14-day retention.

## Technical Debt & Blockers
- The job-matching search service still runs full-table scans on PostgreSQL; adding composite indexes and Redis caching is estimated to take 3 engineering weeks.
- Legacy bulk-email worker drops roughly 4% of interview notification emails under high load with no dead-letter queue.
- Test coverage on the application-submission module is only 38%, causing 3 hotfixes in September.

## Security & Compliance
- Internal security review flagged that raw student phone numbers and personal emails were previously logged in debug traces; logging scrubber was deployed on Sep 22.
- Role-based access control (RBAC) for department coordinators is still pending and targeted for early Q4.
