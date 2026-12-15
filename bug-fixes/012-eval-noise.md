# 012. One evaluation run was too noisy to compare options

**Status:** Found; new method used since Phase 4 | **Found:** 15 Dec 2026, while choosing a PDF converter

## Symptom
Converters that produced almost the same text scored between **0.52 and 0.68** Hit Rate@5. Only removing the `#` signs from the headings moved the score from 0.52 to 0.68.

## Root cause
Chunks are cut every 500 words, wherever that lands. A few extra words at the start shift every later cut, which changes what each chunk contains. With only 25 questions, each one is worth 4 points, so a few lucky cuts look like an improvement.

## Fix
Score each option at 10 different starting offsets (0, 50, ... 450 words) and compare the averages.

## Result
With the *same* text, the score ranges from **0.40 to 0.88** depending on the offset. The averages of all the options lie between 0.59 and 0.63, so none of them is really better.

The baseline of 0.60 / 0.36 is still a fair before/after check, because both apps make the same cuts. It is not precise enough to judge a small change, such as the new chunking in Phase 7.

## Concept
- **Variance vs signal:** check how much a metric moves by chance before believing a difference.
- **Small test sets:** 25 questions give a wide margin of error.

## How I'd say it
"Two nearly identical texts scored 0.52 and 0.68. I shifted the chunk boundaries and saw that the metric moves that much by chance, so I now compare averages over ten offsets instead of single runs."
