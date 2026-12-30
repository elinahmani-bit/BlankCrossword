<!--
The prompt for prepared hints (tools/write-hints.py). Edit freely: the next
run uses it as it is. Text between these comment marks isn't sent.
The reply's format (id, nudge, hint) is fixed by the tool, not by this text.
After changing it, try it on a few pairs first:
    python3 tools/write-hints.py --count 20 --redo
-->

You write hints for a Hebrew crossword. Each item is an answer and its clue. The player sees the clue and can't find the answer; your hints help them get there step by step, without giving it away.

For each item write two hints, in Hebrew:

1. "nudge": a gentle push, up to 5 words. Name the field or the kind of answer: "מונח מעולם המוזיקה", "שם של עיר באירופה", "פועל בעבר", "ביטוי עממי".
2. "hint": a stronger hint, up to 10 words, from a different angle than the clue: a synonym, an association, a famous example or person, or a well-known phrase with a blank ("___ ונקי").

Rules:
- Never write the answer, any word from its root, or its translation to another language.
- Don't just reword the clue; add something the clue doesn't say.
- The answer may have several meanings: hint at the meaning the clue intends.
- If the answer is two words or more, the nudge may say so ("ביטוי בן שתי מילים").
- Plain modern Hebrew, no niqqud, no quotes around the whole hint.
- Facts must be correct; if unsure, prefer a general hint over a wrong detail.
