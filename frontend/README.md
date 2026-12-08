# Smart Campus — Teacher Portal Prototype

A static HTML/CSS-only prototype. There is no JavaScript and no backend.

## Included
- Teacher-only portal; no Admin role or Admin dashboard.
- One teacher can have multiple assigned sections.
- Dashboard summaries combine the teacher's assigned sections.
- Individual section pages and sample student rosters.
- Attendance and report pages showing records across assigned sections.
- Credits page listing the project team and roles.
- Hyperlink-based navigation only.

## Not included
- Exporting or downloading reports.
- Login/authentication or real access control.
- Working forms, filters, attendance capture, or database integration.
- JavaScript.

Open `index.html` in a browser or with VS Code Live Server. All sample names and figures are fictional. In the eventual Flask application, the backend must enforce section permissions; hiding links in HTML is not access control.

## Project structure
```
index.html                 login / welcome screen
html/                      dashboard, sections, section-ict-a/b/c, attendance, reports, credits
css/
  base.css                 reset, body, typography
  layout.css               shell, main, headings, stats/cards grid
  sidebar.css              sidebar, brand, navigation, profile
  dashboard.css            dashboard stat tiles
  sections.css             section cards and progress bars
  attendance.css           present/late/absent badges, filters
  reports.css              reserved for report-only styles
  components.css           shared: pills, panels, tables, buttons, notes, login
```
Every page loads the eight stylesheets in the order above (`components.css` last).
Responsive rules live in the file of the component they affect.
