# Decision briefs for screen and paper

Use this presentation profile when a reader has a choice to make and competing interpretations of the same measurements. The writer supplies the question, the evidence, the source dates and the action that follows.

Open with the shortest sentence that states the decision. Put the relevant comparison underneath it. Give the reader a concrete next check. Keep detailed definitions close enough to retrieve without interrupting that first reading.

For a browser dashboard, load the CSS returned by `style.web_css()` and include `comparison.js`. Call `ProsperoBrief.comparison(rows, options)` and insert the returned HTML. Each row takes a plain-text label and numeric before and after values. Supply a label such as “If the second room opens” and set `conditional: true` for a hypothetical row. Options name the caption, before, after and change columns and may supply a number formatter. Use like units across a table. Missing observations display as a dash, zero remains a measured zero, and the adjacent signed values label the horizontal change bars.

A print generator can read the same table in order. Use the authored row label and displayed numbers, pass the row’s `data-span` to `style.draw_change`, and pass whether `data-evidence` is conditional. The canvas needs line, rectangle, color and graphics-state operations, as used by ReportLab. The helper itself uses the Python standard library. `PRINT_TYPE` supplies point sizes and leading for titles, sections, body, labels and tables. PDF page flow, fonts, bookmarks and source links belong to the caller.

Check the result at phone width and on paper. A reader should be able to recover the question, units, comparison dates, hypothetical assumption and next action without decoding color. A signed change shows direction only. Whether it is desirable depends on the decision.
