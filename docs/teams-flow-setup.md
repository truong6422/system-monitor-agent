# Making the Teams flow accept free-form content

*[Tiếng Việt](vi/teams-flow-setup.md)*

## The problem

A Power Automate flow built for a specific app usually has a hardcoded Adaptive
Card with a **FactSet of fixed labels**:

```
Work:      «statWork»
Git:       «statGit»
Redmine:   «statRedmine»
Claude:    «statClaude»
```

Those labels live inside the card, so **Teams shows them no matter what you send**.
The `text` field is ignored entirely. That's why monitoring alerts show up as
empty rows labelled "Work / Git / Redmine / Claude".

No code change fixes this — the card in the flow has to change.

## The fix

Replace the FactSet with **a single TextBlock carrying free-form content**. After
that, changing the message means editing a YAML file in the project; you never
need to open Power Automate again.

### Steps

1. Go to [make.powerautomate.com](https://make.powerautomate.com) → **My flows**
2. Open your flow → **Edit**
3. Click the **"Post card in a chat or channel"** step (the one with the
   *Adaptive Card* box)
4. **Select all and delete** — the box must be completely empty
5. Paste the block below
6. Verify the first character is `{`, not a space or a bullet
7. **Save**

Step 6 matters. Pasting from a chat or a document can drag in a leading bullet
character, and the flow then fails with
`The specified Teams flowbot message's message body is invalid JSON`.

### The card

```json
{
  "type": "AdaptiveCard",
  "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
  "version": "1.4",
  "body": [
    {
      "type": "TextBlock",
      "text": "@{triggerBody()?['title']}",
      "weight": "Bolder",
      "size": "Medium",
      "wrap": true
    },
    {
      "type": "TextBlock",
      "text": "@{triggerBody()?['text']}",
      "wrap": true,
      "spacing": "Medium"
    }
  ]
}
```

The `@{...}` entries are expressions — Power Automate resolves them, you don't
need to pick dynamic content by hand.

### If that doesn't work

Newer Power Automate designers show dynamic content as **purple chips** and
sometimes refuse hand-typed expressions. In that case paste this instead, then
delete `INSERT_TITLE` / `INSERT_TEXT` and pick the `title` / `text` fields from
the suggestion panel:

```json
{
  "type": "AdaptiveCard",
  "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
  "version": "1.4",
  "body": [
    {
      "type": "TextBlock",
      "text": "INSERT_TITLE",
      "weight": "Bolder",
      "size": "Medium",
      "wrap": true
    },
    {
      "type": "TextBlock",
      "text": "INSERT_TEXT",
      "wrap": true,
      "spacing": "Medium"
    }
  ]
}
```

### Request schema

The trigger step has a **Request Body JSON Schema** box. Replace it with:

```json
{
  "type": "object",
  "properties": {
    "title":       { "type": "string" },
    "text":        { "type": "string" },
    "actionLabel": { "type": "string" },
    "actionUrl":   { "type": "string" }
  }
}
```

Extra fields are ignored rather than rejected, so sending more than this is safe.

## Why only four fields

Everything variable lives inside `text`:

| Field | Role |
|---|---|
| `title` | Bold heading |
| `text` | Entire body, Markdown-aware |
| `actionLabel` | Button caption |
| `actionUrl` | Where the button goes |

Adding a button is optional — a link inside `text` works just as well and is
harder to miss. To add one, append this before the closing brace:

```json
  ,
  "actions": [
    { "type": "Action.OpenUrl", "title": "Open dashboard", "url": "http://127.0.0.1:8770" }
  ]
```

## Markdown in `text`

Adaptive Cards support a subset:

```
**bold**    _italic_    [link](https://example.com)
- bullet
```

A blank line separates paragraphs.

## Newlines

Power Automate concatenates your values into the middle of the card's JSON blob.
A real newline breaks that JSON and Teams renders nothing.

Handled automatically: the app sends `\n` as two characters
(`TEAMS_ESCAPE_NEWLINES=1`, on by default). Quotes and backslashes are escaped the
same way, since Claude writes things like `press "Ctrl+Shift+Esc"` which would
otherwise break the card.

Set `TEAMS_ESCAPE_NEWLINES=0` if your flow takes raw text without an Adaptive Card.

## Verifying

```bash
.venv/bin/python -m src.cli teams-preview --kind alert   # show the JSON
.venv/bin/python -m src.cli teams-test --kind alert      # send for real
```

Still seeing the old labels? The flow wasn't saved, or `TEAMS_WEBHOOK_URL` points
at a different flow.

## Where flow errors show up

An HTTP 202 means Power Automate accepted the request — failures happen afterwards,
inside the flow, and never reach the caller.

**My flows** → click the flow name → **28-day run history** at the bottom → open
the most recent run → the step with a red ❌ is the broken one.

Common failures:

| Message | Cause |
|---|---|
| `message body is invalid JSON` | Stray character before `{`, or an unescaped quote |
| `InvalidTemplate` | Malformed expression syntax |
| `The adaptive card is invalid` | Card parses but Teams rejects it, usually an empty required field |

## Sharing one flow across apps

Any app sending these same four fields can reuse this flow. In this setup both
`system-monitor-agent` and `daily-agent` do, so there's one flow and one message
format to maintain.
