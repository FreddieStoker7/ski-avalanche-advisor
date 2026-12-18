# Question page: design (step 2)

Short design for milestone 2 of [the design doc](../../design_doc.md): one web page for asking a question and reading the answer.

## Intent

The design doc's user is an English-speaking skier who can't read a French bulletin or the danger scale fluently. This page is where they ask "is it safe off-piste tomorrow, and which slopes are riskiest?" and get the answer at a glance. It is also what the demo video (step 10) shows. Real answers arrive in step 6, so for now the page sits on top of the placeholder `/ask`.

## Goals

- A page at `/` with a question box, the answer, its sources with dates, and the disclaimer (design doc §9, step 2).
- A **summary first** layout. When an answer has a danger rating, show it above the text: the level number in its official colour, its English name, the day it applies to, and the riskiest slopes.
- Works on a phone and with JavaScript turned off.

## Non-goals

These are for later steps or out of scope:

- real answers (step 6) and bulletin parsing (step 3);
- a danger-rose graphic;
- more than one altitude band in the summary;
- avalanche problem types in the summary;
- visual polish beyond clean and readable;
- any JavaScript framework or build step.

## Anti-goals

These would be failures even if everything else works:

- **A made-up danger level on the public page.** Until real bulletins arrive, the placeholder returns no summary and no badge appears.
- **A page that could pass for an official safety service.** The disclaimer, a link to Météo-France and the attribution are always visible.
- **A page that only works with JavaScript.**

## Approaches

- **A: Answer as text.** A paragraph, then sources, then the disclaimer. It's the smallest change and `/ask` stays the same. The drawback is that readers have to find the danger level inside the paragraph.
- **B: Summary first, then text. Chosen by Freddie.** The level, its name, the date and the riskiest slopes stand out above the paragraph. Because these come from the bulletin's own data (danger level, aspects and altitudes, per design doc §3) rather than from the AI's wording, the code can guarantee the §5 rule that every answer states the danger level. It costs a few extra response fields and about 1–2 hours across steps 2, 3 and 6.

## Decisions

These were agreed with Freddie or are my calls, as marked.

- **Response shape:** `/ask` gains `summary`, which is null when there's nothing to rate. It holds:
  - `level` (1–5) and a derived `level_name`;
  - `valid_for` (a date);
  - `riskiest_aspects`: compass points from N to NW, de-duplicated and in compass order;
  - `above_m`: the altitude in metres above which the danger is concentrated, or empty.
- **Level names (EAWS):** 1 Low, 2 Moderate, 3 Considerable, 4 High, 5 Very high.
- **Colours:** levels 1–4 use the EAWS published colours: #ccff66, #ffff00, #ff9900 and #ff0000 ([avalanches.org downloads](https://www.avalanches.org/downloads/)). EAWS publishes no colour for level 5, so *my call* is black (#000000) with a red #ff0000 border and white text.
- **How the page is built (my call):** the server fills in a Jinja2 template, which comes with FastAPI, so nothing new is installed. The form uses `GET /?q=…`, so each answer has a link you can share and the Back button works. A few lines of JavaScript only add the "Thinking…" state for the slow first request after the app has been idle. I chose server rendering over building the page in JavaScript because every state of the page can then be tested in pytest.
- **One shared answer function (my call):** both `/ask` and the page call `answer_question(question)`. Step 6 replaces that one function.
- **Disclaimer (my call):** shown once, always, directly below the answer area. It is the `DISCLAIMER` text.
- **Official link (my call):** <https://meteofrance.com/meteo-montagne>. Météo-France has no stable page for the Oisans bulletin alone, and its own resort pages link to this one.
- **Fixed page text:**
  - Title: "Ski and avalanche advisor · Les Deux Alpes"
  - Heading: "Ski and avalanche advisor"
  - Intro: "Ask about avalanche risk at Les Deux Alpes (Oisans). Answers come from Météo-France's daily avalanche bulletin."
  - Question label: "Your question"
  - Example in the empty box: "Is it safe to ski off-piste at Les Deux Alpes tomorrow, and which slopes are riskiest?"
  - Buttons: "Ask", and "Thinking…" while waiting
  - Summary lines: "Danger level 3 of 5 · for Fri 18 Dec 2026" and "Riskiest slopes: N, NE, E above 2,200 m". When all eight directions are listed, the slopes line says "all aspects".
  - Sources: "Sources", with "· published Thu 17 Dec 2026" when a source has a date
  - Error: "Please type a question of up to 500 characters."
  - Footer: "Official Météo-France avalanche bulletins" (the link), and "Avalanche data: Météo-France, reused under Licence Ouverte 2.0."

## For later steps

- **Step 3** should give the parsed bulletin enough to fill `DangerSummary`: the highest level, the date it is valid for, the aspects and the altitude.
- **Step 6** must take `summary` from the parsed bulletin and never from the AI's text. When the advisor declines, it returns `summary: null`.

## Left to the builder

Spacing, fonts (the system font stack is fine) and any HTML structure beyond the IDs, classes and text named in the plan.
