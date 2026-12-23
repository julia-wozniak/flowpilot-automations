# 06 Employee Onboarding

**Client (fictional):** FlowPilot Studio, a small B2B automation agency.
**Business area:** HR, onboarding of new employees.

[![Walkthrough video: one new hire end to end, the same form sent twice, a form with errors and a calendar failure](video/thumbnail.png)](https://www.youtube.com/watch?v=kRVmIVX0GG8)

Walkthrough video (3 min): one new hire from the form to the first week, the same form sent twice, a form with errors, and a real Google Calendar failure.

## The problem

When someone new joins, HR repeats the same steps every time:
- create a folder and copy the welcome pack
- book the first meetings
- write a welcome email
- tell the manager what to prepare

Steps get forgotten, dates fall on a holiday, and a form sent twice creates everything twice. Nobody sees which onboardings are complete and which are only half done.

## What the workflow does

![The workflow in n8n](screenshots/workflow-canvas.png)

The flow is long, so here it is in two parts as well:

![Part 1: intake, checks and duplicate check](screenshots/workflow-canvas-part1.png)

![Part 2: folder, meetings, welcome email and report](screenshots/workflow-canvas-part2.png)

1. HR fills in a **Tally form** (name, email, department, position, manager, manager email, start date), which calls the webhook. For tests, `Run With Sample Hire` sends the same Tally body.
2. **Checks the form with rules, not AI:**
   - all fields are filled in
   - the emails are valid
   - the start date is in the future, a working day, not a Polish public holiday, and at most a year ahead

   If anything is wrong, HR gets an email listing the problems and nothing is created.
3. **Duplicate check:** if the employee's email is already in the **Employees** sheet, HR is told the form was sent twice and nothing is created again.
4. Builds a **fixed checklist per department** (Marketing, Sales, Engineering, Finance, or a default list) and picks the onboarding buddy. Access is not granted automatically: the checklist is a list of tasks for a person.
5. Registers the employee in **Employees** with the status `In progress`.
6. In Drive, creates the employee's folder, copies the **welcome pack** template into it and saves the checklist as a text file.
7. Books **3 calendar meetings**:

   | Day | Meeting | Attendees |
   |---|---|---|
   | Day 1, the start date | Welcome with the manager | Employee and manager |
   | Day 2, the next working day | HR session | Employee |
   | Day 5, the fifth working day | Check-in | Employee and buddy |

   Weekends and public holidays are skipped. The attendees are added to the events but no invitations are sent, so HR decides when to send them.
8. **Claude Haiku 5.5 writes only the opening paragraph** of the welcome email. The greeting, schedule, folder link and signature come from a template. Code checks the paragraph and uses a template paragraph instead if:
   - it contains a number or a link
   - it is too short or too long
   - the model call failed
9. Saves the welcome email as a **Gmail draft**. HR reads it and sends it.
10. Posts a **Slack note for the manager** with the first-week schedule, the checklist and the folder link.
11. Sets the status to **Ready** only if every step worked. Otherwise the status stays **In progress**, HR gets an email listing what to finish by hand, and the Slack note says so too.

## Design decisions

| Decision | Why |
|---|---|
| Form checks and the checklist are rules, not AI | Both must be the same every time and easy to audit. A model has nothing to add to "is this a working day". |
| AI writes one paragraph, everything else is a template | Dates, times, names and links must be exact. The model is used only for a warm tone, and code rejects any number or link in its text. |
| Welcome email as a draft, not sent | It is the first message a new employee gets from the company. A person reads it before it goes out. |
| Meetings without sending invitations | Booking is safe to automate. Sending invitations to people outside the company is HR's decision. |
| No access granted automatically | Accounts and permissions need a person to approve them. The checklist says what to request. |
| Duplicate check by email | Forms do get sent twice. The second one must not create a second folder, second meetings and a second email. |
| Status `Ready` only when every step worked | One failed step (an expired calendar connection, for example) must not look like a finished onboarding. Drive, Calendar, Gmail and Slack steps continue on error, a summary step checks each one, and HR gets a list of what is missing. |
| Working days skip Polish public holidays | The test hire starts on 4 January 2027. Day 5 is 11 January, not 8 January, because 6 January is a holiday. |
| Employee row is written before the files | If the run stops halfway, the duplicate check still sees the employee, and the sheet shows `In progress`. |

## Nodes

`New Hire Form` (webhook) / `Run With Sample Hire` → `Sample Hire Form` → `Normalize Hire` → `Config` → `Validate Hire` → `Valid Hire?`

- **Invalid:** `Email HR: Not Processed`
- **Valid:** `Load Employees` → `Check Not Already Onboarded` → `New Employee?`
  - **Already there:** `Email HR: Not Processed`, with the duplicate message
  - **New:**
    1. `Department Checklist`
    2. `Register Employee` (Sheets)
    3. `Create Onboarding Folder`, `Copy Welcome Pack`, `Save Checklist` (Drive)
    4. `Book Day 1 Welcome`, `Book Day 2 HR Session`, `Book Day 5 Buddy Check-in` (Calendar)
    5. `Write Welcome Intro (AI)` (Haiku 5.5 + `Welcome Paragraph Schema`)
    6. `Assemble Welcome Email`
    7. `Create Welcome Draft` (Gmail)
    8. `Summarise Results`
    9. `Notify Manager` (Slack)
    10. `Mark Complete` (Sheets)
    11. `Anything Missing?` → `Email HR: Finish by Hand`

Both rejection cases use one HR email node. The message comes from the step that rejected the form. Any other failure goes to the shared `FlowPilot – Error Handler`.

## Tests

Run on 2026-12-21 with real Sheets, Drive, Calendar, Gmail, Slack and the real model (OpenRouter, Claude Haiku 5.5). Only the manual trigger was pinned. The inputs are in `sample-data/test-cases.json`.

| # | Case | Expected | Result |
|---|---|---|---|
| 1 | Valid hire (Ewa Malinowska, Marketing, starts 2027-01-04) | Folder and files, 3 meetings on 4, 5 and 11 January, draft, Slack note, status Ready | Pass (execution 2986): all 7 steps worked. `meetings_created` 3, status `Ready`, no HR email. |
| 2 | Same form sent again | Nothing created, HR told | Pass (2983): "New hire form sent twice: Ewa Malinowska" with the existing employee ID |
| 3 | Bad email and a start date in the past | Rejected with both errors, nothing created | Pass (2984): both errors listed, Employees not even read |
| 4 | A step fails | Run continues, status In progress, HR gets the list | Pass, for real (2982): the Calendar credential had expired, so all 3 meetings failed. Status stayed `In progress` and HR got "needs a hand". The Slack note ended with a warning. |

The first test runs found three problems, all fixed:
- The Calendar node did not accept `primary` as the calendar ID. It needs the calendar's email address.
- Slack turned "09:30:" into an emoji (`:30:`).
- The model started its paragraph with "Ewa, …" right after "Hi Ewa,".

Examples of the outputs are in `sample-data/`:
- `example-welcome-email.txt`
- `example-slack-message.txt`
- `example-hr-emails.txt`
- `sheet-employees.csv`

## Setup

1. Import `workflow.json`.
2. Credentials: Google Sheets OAuth2, Google Drive OAuth2, Google Calendar OAuth2, Gmail OAuth2, Slack, OpenRouter.
3. Create an `Employees` tab with the header from `sample-data/sheet-employees.csv`. Set the sheet ID in `Load Employees`, `Register Employee` and `Mark Complete`.
4. In Drive, create:
   - an `Onboarding` folder
   - a "Welcome pack" Google Doc to use as the template
5. In `Config`, set:
   - `company_name`, `hr_email`, `hr_contact` (the email signature)
   - `slack_channel_id`
   - `onboarding_folder_id` and `welcome_template_id`
   - `calendar_id`: the calendar's email address, not `primary`
   - `sheet_id`
   - optionally `ai_model`
6. Edit the checklists and buddies in `Department Checklist`.
7. In Tally, create a form with the fields `Employee name`, `Email`, `Department` (dropdown), `Position`, `Manager`, `Manager email` and `Start date`. Add a webhook to the production URL of `New Hire Form`. The labels must match, because `Normalize Hire` reads the fields by label.

## Limitations

- The public holiday list covers 2026 and 2027 only. It is a fixed list in `Validate Hire` and needs a yearly update, or a calendar of holidays instead.
- Meeting times are fixed: 09:30, 10:00 and 14:00. The workflow does not check whether the manager or buddy is free.
- No access is granted and no accounts are created. That stays on the checklist for a person.
- The webhook has no secret. In production, add a Tally signing secret check or a header secret before going live.
- One department per hire, and the department list is fixed. An unknown department gets the default checklist, and the sheet notes that.
- A changed start date for someone already onboarded is not handled. The duplicate check stops the second form and HR updates the onboarding by hand.
