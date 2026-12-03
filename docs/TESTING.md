# Testing by hand

Automated tests cover the logic. This checklist is for what a person should see, about 15 minutes before a release.

Start with a clean stack: `docker compose down -v`, then `docker compose up --build`. Open http://localhost:5175.

## Without authentication

- [ ] The header shows "Database connected" and no sign-in
- [ ] **Run SQL**: each example button gives the findings in its "Expected" line
- [ ] **Healthy index scan** says "No problems found"
- [ ] **$1 generic plan** shows the mode "Generic plan ($n)"; with "Run the query" ticked it explains why that is not possible
- [ ] "Show node" on a finding selects that node in the tree
- [ ] "Copy SQL" copies the statement
- [ ] `DELETE FROM orders` is refused with a clear message, and old results disappear
- [ ] `SELECT pg_sleep(30)` with "Run the query" stops after 5 seconds
- [ ] `SELECT email::int FROM customers` with "Run the query" gives an error that contains no e-mail address

## Paste mode without a database

- [ ] `docker compose stop db`, wait 10 seconds, reload: the header says the database is unreachable
- [ ] **Paste plan JSON** still works with every example
- [ ] `{"bad": 1}` gives a message that says what is missing
- [ ] `docker compose start db`: Run SQL works again without a restart of the API

## With authentication

Create three keys (viewer, analyst, operator), put the entries in `API_KEYS` in `.env`, and run `docker compose up -d`.

- [ ] The page asks for an API key; a wrong key shows an error
- [ ] **viewer**: paste works, Run SQL explains that it needs the analyst role
- [ ] **analyst**: Run SQL works, "Run the query" is disabled
- [ ] **operator**: everything works
- [ ] Reloading keeps you signed in; a new tab asks again
- [ ] "Sign out" also removes the results from the screen
- [ ] `docker compose logs api` shows `planwise.audit` lines with the key's name and without SQL

## Keyboard and screen sizes

- [ ] The whole page works with Tab, arrows, Enter and Space, and the focus is always visible
- [ ] In the tree: ↑ ↓ move, → opens or goes to the child, ← closes or goes to the parent, Home and End work
- [ ] Ctrl+Enter submits from every text box
- [ ] At phone width nothing scrolls sideways

## AI (needs a key in `.env`)

- [ ] "Explain in plain English" adds a summary that matches the findings
- [ ] With a wrong `AI_API_KEY` the findings still appear, with a warning instead of the summary
