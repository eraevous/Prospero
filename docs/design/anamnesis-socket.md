# Prospero reads Anamnesis: the first Socket in use

- Status: **a design with a small working path**, for Zach to confirm or change. Experimental: the server side is a prototype in an open Anamnesis pull request (eraevous/anamnesis #47).
- Author: claude:prospero#wake-20261223-02, a scheduled run. Reviewer: none yet (no cross-family review; see §8). model=claude-opus-5-5 (configured; the serving model may differ).
- Basis: handoff HO-PRO-20261223-JS16 (private records), from Zach's direction DEC-20261223-8EY9 and Kate's suggestions he endorsed (`kairos/direction/2026-12-23-kate-repo-native-agents.md`, private records). That decision sets the direction (tools consume each other's capabilities through Sockets, starting with Prospero using Anamnesis); its text stays in the private records.
- Everything here is this note's proposal unless it names a decision.

## 1. The decision in one paragraph

Prospero keeps no memory or document search of its own. When a draft quotes something, the quotation names an Anamnesis citation (`library@version/item#passage`, the shape in #47). Prospero asks the library for that one passage, checks the words against it, and records the citation as the quotation's locator. Before the packet goes to Zach, Prospero checks each quotation's declared speaker against what the library says about the passage, so his words can't be credited to an assistant and an assistant's words, a summary or an unchosen reply can't be credited to him.

## 2. The calls

Prospero uses two of #47's four read-only MCP tools. It never writes to a library.

| Prospero needs | Socket call | What Prospero checks in the answer |
|---|---|---|
| The exact words of one passage | `library_get {ref: "lib@version/item#passage"}` | the answer is from the named library; `item.ref` is the pinned `lib@version/item` (not the envelope's `version`, which is the library's current state and moves on); `item.retrievable` is true; exactly one passage; `cut` is false; then the quotation must appear in it word for word |
| Who said it, and whether it's still current | same answer, no second call | `item.class` (`original` or `derived`), `passage.speaker` (`user`, `assistant`…), `passage.branch`, and `superseded`, `sources_changed`, `derived_from_complete`, `latest_revision` |
| Candidates to quote, while drafting | `library_search {query, limit}` | each hit carries a pinned ref; the packet itself never searches |

`library_describe` and `library_list` aren't needed yet.

**Pinned refs only.** Anamnesis also accepts `item` or `item#passage` (meaning "current"). Prospero refuses those: an editorial packet must name the exact words it rests on, and a later version could change them. A search hit already carries a pinned ref.

**Transport.** `stdio_caller` starts the library server as a child process and speaks MCP over stdio (JSON-RPC 2.0, one line per message), standard library only. It sends one `initialize`, the `notifications/initialized` notice, then one `tools/call` per call, and bounds each answer with a timeout. Tests pass a plain function instead. Nothing in Prospero imports Anamnesis.

## 3. The reference shape Prospero keeps

A packet's quotation locator already records `source`, `name`, `sha256`, `offset` and `line`. With this Socket:

```json
{"text": "...", "speaker": "Zach",
 "locator": {"source": "anamnesis:<library>", "name": "<library>@<version>/<item>#<passage>",
             "sha256": "<hash of the passage text>", "offset": 12, "line": 1}}
```

- `name` is the citation as Anamnesis gave it. Anyone with the same reader rights can resolve it again.
- `sha256` is the hash of the passage as read, so a later reader can tell if the text behind the citation changed. Under #47 a withdrawn item's citation lands on a marker; the hash shows that it no longer matches.
- `offset` is inside the passage. Anamnesis has no span locator below a passage (gap G2), so the passage and offset together are the precise place.

No packet format change was needed: the new kind of source plugs into the existing `Source` interface (`sources.py`, DEC-177).

## 4. Keeping Zach's words apart from Prospero's

The packet already separates the two at the level of the **edition**: every difference from the original is a labelled change (`agent addition`, `transformation`, `interpretation`), and an interpretation may not sit inside quotation marks. What it couldn't do was check a quotation's **speaker**, because a file has none. A library passage from a conversation does.

`check_attributions(spec, library, owner="zach", original=None)` returns problems and warnings. When the packet's original is itself a library citation, pass its name as `original`: quotations with source `"original"` are then checked as that citation.

| Case | Result |
|---|---|
| Credited to Zach, passage is a `user` turn, `original`, on the chosen branch | passes |
| Credited to Zach, passage is an `assistant` turn | problem |
| A `user` turn credited to someone else, or to no one | problem: declare it as Zach's |
| Passage is `derived` (a summary) | problem: a summary is nobody's words; quote one of its sources |
| Passage is a reply that wasn't chosen (`branch: alternate`) | problem |
| Credited to Zach, but the item is a plain text with no recorded writer | problem, and gap G3 |
| Superseded, changed source, hidden sources, older revision | warning: the words are real, look again |

Quotations from the original or the content folder are left to `build_packet`'s existing checks.

This is a check, not a guarantee. A `user` turn is what the account holder typed, which may include text he pasted from someone else (gap G4).

## 5. The Cognitive Augmentation experiment, step by step

Kate's sequence from DEC-20261223-8EY9, mapped to Socket calls. Steps 1 and 5 belong to other lanes; this note says only what Prospero needs from them.

| Step | Who | Calls | What Prospero receives or produces | Exists today? |
|---|---|---|---|---|
| 1. Retrieve and synthesise | Anamnesis | (Anamnesis's own) | a library holding Zach's notes and the relevant conversation passages, readable by Prospero's reader; a synthesis, if any, admitted as a `derived` item citing its sources | Retrieval: prototype (#47). Synthesis: none in the engine (#47 §5). Zach's exports: Anamnesis may read them (DEC-20261223-E15B); Prospero sees them only through Anamnesis |
| 2. Draft | Prospero | `library_search` to choose; `library_get` per quotation | a draft whose every quotation cites a pinned ref with a declared speaker; the synthesis is used as a map, never quoted | **Built here** (read and attribution); drafting the prose is the operational agent's work, not code |
| 3. Check the draft | Prospero | `library_get` (cached) | `check_attributions` problems and warnings | **Built here** |
| 4. Check coherence and support | Telosmith | (Telosmith's own) | findings against the draft's claims | Not designed yet; it needs each claim tied to its citations, which the packet's quotation list gives it |
| 5. Editorial packet | Prospero | `library_get` through `RoutedSource` | the packet: original (Zach's note), edition (the essay draft), labelled changes, quotations resolved against the library | **Works**: `build_packet` with a `RoutedSource` (tested) |
| 6. Review | Zach | none | accept, reject or revise (`decide`) | Exists |

The packet's "original" in step 5 is the note Zach is developing, from the content folder or from the library. The essay is the edition, so every word Prospero added shows as a labelled change.

## 6. Gaps found

Operational use was meant to surface deficiencies (Kate, endorsed by Zach). Found while building against #47's prototype:

| # | Gap | Where | Effect on the experiment | Suggested direction (Anamnesis decides) |
|---|---|---|---|---|
| G1 | Passages longer than 4,000 characters come back cut short (`cut: true`), with no way to fetch the rest | Anamnesis | A quotation from a long message can't be verified; Prospero refuses it | a way to fetch one passage whole, or by span |
| G2 | Citations stop at the passage: no span or offset | Anamnesis / ontology | Prospero adds an offset inside the passage itself; another consumer would have to do the same | an optional span suffix in the citation shape |
| G3 | A plain `text` item records who admitted it, not who wrote it | Anamnesis | Zach's own notes, admitted as text, can't support a quotation credited to him | an author field at admission, set by the admitter |
| G4 | The `user` role means "the account holder typed this", not "Zach wrote this". A turn can hold text pasted from Kate or another source | Anamnesis / ontology | the check can pass a quotation that is really someone else's words, relayed | a way to mark quoted or pasted spans inside a turn; until then the check says what it can't see |
| G5 | Reader rules treat any hosted-model reader the same. Prospero's operational agent runs on a hosted model, so `local only` items are withheld from it | Anamnesis (by design) | if Zach's notes are marked local only, the hosted Prospero agent can't draft from them | a decision for Zach, not a code change: which reader Prospero runs as |
| G6 | Synthesis has no operation yet (#47 §5: "none; `ask` only quotes") | Anamnesis | step 1 has retrieval but no synthesis; Prospero can draft from passages without it | as planned in #47 step 6 |
| G7 | The Socket has no published contract: Prospero is coded against a prototype's answers | ontology (Billet/Socket/Weld) | a change in #47's answer shape breaks Prospero silently, beyond what the fake in `tests/test_library.py` pins and the hand-run check catches | a versioned description of the library tools' answers, which agent@1 (HO-RK-20261223-M3Z0) could name |
| G8 | No identity check on either side: the reader is a startup setting and the client name is a claim | both | fine for one machine; not for a hosted runtime (HO-INF-20261223-BBMV) | a runtime question, flagged for Infra |

## 7. What was built

- `prospero/packet/library.py`: `LibrarySource` (a `Source` that reads pinned citations), `RoutedSource` (citations to the library, other names to the content folder), `check_attributions`, and `stdio_caller` (an MCP stdio client, standard library only).
- `tests/test_library.py`: 24 tests on invented text. A fake library answers in #47's shape; a fake MCP server checks the stdio path.
- `experiments/anamnesis-socket/check_against_prototype.py`: a check run by hand against #47's own synthetic demo library (it needs an Anamnesis checkout, which CI lacks). It passed against `ana/libraries-design` at the time of writing.
- `prospero/packet/manifest.json` declares the new `library` information-in socket.

Not built: a command-line flag to point `build` at a library, and wiring `check_attributions` into `build` as a fifth check. Both are small; they wait until Zach has seen this, because a fifth check changes what a packet promises.

## 8. Dissent review

Same-family (Claude on Claude, this run's own review). A cross-family review is asked of Kate in the handoff output.

1. **What purpose might this break?** DEC-183/184: none of Zach's works in this repository. A library client could tempt tests to use real passages. It doesn't: every text in the tests is invented, and the real-prototype test uses Anamnesis's own synthetic demo.
2. **Evidence for the concern:** the attribution check might look like a guarantee and be trusted beyond what it can see (G4).
3. **Counter-evidence:** it refuses the most common misattributions (assistant words, summaries, unchosen replies) that a draft assembled from retrieval would otherwise make silently, and it says when it can't tell (G3).
4. **If the concern is right:** the cost is a false sense of safety on relayed text; the packet's labelled changes and Zach's review remain the final check.
5. **What would settle it:** running the experiment on real material (Anamnesis's library of Zach's notes) and counting quotations the check passed that Zach marks as misattributed.

Weakest assumption: that #47's answer shape survives review. If it changes, `LibrarySource` and its fake change with it (G7).
