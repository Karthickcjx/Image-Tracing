# Moderated designer sessions

The prepared [participant card](../build/ux/session/Task.html) uses [Rosette.png](../build/ux/session/Rosette.png). Keep the two files together. Open the PNG in Filigree and display or print the card separately. Use a fresh copy for each participant and record observations in [Notes.csv](../build/ux/session/Notes.csv). The reference spans the top of the loop to the bottom of the pendant. The assigned 86 mm is for this exercise only. Run python -m tools.ux_session to recreate the drawing and verify both corrections and DXF output on the default preset. This check does not measure usability.

Recruit 3–5 jewellery designers with a mix of tracing experience. Allow 20 minutes each. Use a clean local Windows profile, the Guided build and a copy of the same drawing in a writable folder. Mark two unambiguous reference points on the printed task sheet. Use an agreed test dimension of 86 mm. This exercise does not validate manufacturing dimensions. Prepare a card with two intended corrections, such as changing a bead to a pearl and renaming a stone. Confirm both targets exist on that drawing before the session.

Ask permission before taking notes or recording. Use anonymous participant IDs. Explain that the software is being tested and that they can stop any time. Ask them to think aloud. Show no demo. Start the timer when they see the window.

## Participant task

“Open this drawing. The distance between the marks is 86 mm. Set the size, trace the design, make the two corrections on the card and export a DXF. Show me where you saved it and how you know whether it is ready to use.”

Then ask them to undo and redo one change, save a project, reopen it, and explain what would happen if they skipped setting the size. For a separate optional exercise ask them to find Smart pick, try it on a bead and tell you what changed.

## Facilitator sheet

Use one row per stage. Log time from task start, clicks, wrong turns, pauses over five seconds, requests for help, verbatim comments and recovery. If stuck for 30 seconds ask “What would you expect here?” Record any further assistance and mark that step assisted. Never suggest where the next control is before recording the attempt.

|Participant and stage|Elapsed time|Clicks|Errors|Pauses|Help|Quote or observation|
|---|---|---|---|---|---|---|
|Open|||||||
|Scale|||||||
|Trace|||||||
|Fix two parts|||||||
|Export and locate|||||||
|Save and reopen|||||||

Check the report for the 86 mm reference, both intended corrections, DXF path, units and read-back. Record whether they mistook a review badge for a physical accuracy guarantee. Count unassisted completion separately. Compare total and per-stage median times and ranges. Keep waiting for computation separate from thinking time. The seven-click baseline excludes edits and is not a target for the correction task.

## Short survey

Rate each from 1 (strongly disagree) to 5 (strongly agree).

- I knew what to do next.
- I could correct a mistake confidently.
- I understood which parts needed checking.
- I knew what size and file I was exporting.
- I could do this again without help.

Ask what felt slowest, which words were unclear and which single change would help most. No participant results have been collected.
