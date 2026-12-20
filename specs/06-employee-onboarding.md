# 06 Employee Onboarding: spec

**Problem.** For every new hire HR creates a folder, books intro meetings, writes the welcome email and tells the manager. Steps are forgotten and every department does it differently.

**Trigger.** Tally form "New hire" filled in by HR (live). Manual trigger with sample data (testing).

## Nodes

| # | Node | Type | Why |
|---|---|---|---|
| 1 | New Hire Form | Webhook (Tally) | |
| 2 | Normalize Hire | Edit Fields | |
| 3 | Validate | IF | Required fields, start date is a weekday in the future, email valid |
| 4 | Check Not Already Onboarded | Google Sheets lookup (Employees, by email) | Re-submitting the form must not create a second folder and meetings |
| 5 | Department Checklist | Code | Fixed checklist per department (Marketing, Sales, Engineering, Finance, default). Rules, not AI. |
| 6 | Register Employee | Sheets append, status In progress | |
| 7 | Create Onboarding Folder | Google Drive: copy template folder, rename | |
| 8 | Book Intro Meetings | Google Calendar ×3: day 1 welcome with manager, day 2 HR, day 5 buddy check-in; skip weekends | |
| 9 | Welcome Email Draft | Gmail draft (Haiku 5.5 personalises the intro paragraph; dates and links by template) | |
| 10 | Notify Manager | Slack | Checklist and links |
| 11 | Mark Complete | Sheets update: meetings_created, welcome_draft_created, status Ready | Partial failure leaves status In progress, and the error workflow reports it |

Demo note: no access to real company systems is granted. The checklist lists those tasks for a person.

## Tests

| # | Case | Expected |
|---|---|---|
| 1 | Marketing hire starting Monday 2027-01-04 | Folder, 3 meetings on weekdays, draft, Slack, status Ready |
| 2 | Same form sent twice | Second run stops at the duplicate check |
| 3 | Start date in the past | Rejected, HR notified |
