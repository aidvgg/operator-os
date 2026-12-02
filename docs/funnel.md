# Outreach follow-ups

Try the fictional CSV from the repository root.

    scripts/funnel --config knowledge/ops/funnel.json --as-of 2026-04-10

Six contacts received outreach and one replied. COAST-01 was due April 8, COAST-02 is due April 10 and COAST-03 is due April 13. Run scripts/funnel for the current date. Add --json for machine-readable output.

The heading identifies the shipped data as fictional even when no follow-ups are due. The JSON mode is fictional_demo for the shipped config and configured for other configs.

## Use your own tracker

From the repository root, create the personal directory and copy the example config on first use.

    mkdir -p personal
    if [ ! -e personal/funnel.json ]; then
        cp knowledge/ops/funnel.json personal/funnel.json
    fi

Edit personal/funnel.json. Replace ../../templates/funnel-demo.csv with the path to your tracker, relative to personal/. For example, save the CSV as personal/My contacts.csv and set the path to "My contacts.csv". Use the explicit demo command above to try the bundled CSV. A personal config pointing to that CSV or an unchanged copy of it reports a gap and omits fictional follow-ups. Update the column names to match your file, then run scripts/funnel. It picks up the personal config automatically.

Git ignores personal/. You can also use an absolute tracker path or select a different config. Quote paths with spaces on the command line.

    scripts/funnel --config "/path to settings/funnel.json"

Example configuration for a CSV beside the config file:

    {
      "follow_up_days": 5,
      "sources": [{"label": "Outbound", "path": "My contacts.csv"}],
      "columns": {
        "id": "Contact ID", "sent": "First sent", "reply": "Replied on",
        "followed": "Follow-up sent", "held": "On hold"
      }
    }

CSV uses the Python standard library. For Excel workbooks, install openpyxl for the Python interpreter running the command. Use one source per tab or CSV, each with a distinct label. For example:

    {"label": "Referrals", "path": "My pipeline.xlsx", "tab": "Introductions"}

All sources share one header mapping. Use separate configs for different layouts. The command reads local files and works offline.

## Prepare the columns

Put the header on the first row and each contact on a separate row. Map each field to a distinct header. Matching ignores case and surrounding whitespace. Use opaque IDs of up to 64 ASCII letters, digits, hyphens or underscores. IDs must be unique within each source. Across sources, the label and ID identify the row. List each cohort once. The report prints source labels and IDs, omitting names, notes and unreadable cell contents.

Enter dates as YYYY-MM-DD or native spreadsheet dates. Use the actual first send date. A blank send date with no later activity represents an unsent contact. A blank reply or follow-up date means that event has not been recorded. Use yes for held contacts and no or an empty cell for active ones. Include all five columns, including empty trailing cells in CSV. Enter literal values or export a values-only copy when the sheet uses formulas.

The sent total counts one initial send per contact row. The reply total counts one dated response per sent row. Both include held contacts. An active sent row with no reply or completed follow-up is due after the configured number of calendar days. A zero-day interval makes it due the same day. A single recorded follow-up closes the reminder.

The --as-of option includes send, reply and follow-up events through the selected date. The hold flag reflects the current file. Use a saved copy to reproduce past hold decisions.

A complete report exits with status 0. A missing source, ambiguous header, invalid event date or incomplete record produces a gap and exit status 1. An affected JSON total is null. A tracker with just the complete header returns zero. When gaps exist, the list shows only confirmed outstanding follow-ups. Use the source label and, for row issues, the row number to check the tracker.
