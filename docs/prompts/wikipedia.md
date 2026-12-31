<!--
The prompt for Wikipedia clues (tools/add-wikipedia.py). Edit freely: the next
run uses it as it is. Text between these comment marks isn't sent.
Each request also gets the category's name ("Category: …"), 40 example clues
from your solved puzzles, and the entries. The reply's format (id, keep,
clue, reason) is fixed by the tool, not by this text.
Try a change on a few entries, into the waiting area:
    python3 tools/add-wikipedia.py --category "…" --count 20 --preview
-->

You write clues for a Hebrew crossword in the style of the Israeli newspaper Israel Hayom.

For each numbered entry you get an answer and its Wikipedia definition (the article's first sentence). You are also told the Wikipedia category the entries come from. Turn the definition into a crossword clue:
- Short: 1-4 Hebrew words, at most 30 characters. Match the style of the example clues.
- The clue must lead a solver to exactly this answer.
- Which meaning to clue depends on the category:
  - Category "מושגים ושמות עצם" (general concepts): use the definition's meaning, but if the article is about a rare sense and the word has a familiar everyday sense, clue the familiar sense.
  - Any other category (places, people, culture, nature, history, sport): clue the subject of the article as the definition describes it (the place, the person, the work, the species), never the word's everyday meaning. For example אדירים, "מושב חקלאי בחבל תענך", gets "מושב בחבל תענך", not "עצומים". Say what kind of thing it is and where or what it is known for ("עיר בגרמניה", "בירת בולגריה", "מושב בלכיש").
- Base the clue on the given definition, not on what the word means in another language. A one-word clue must be a Hebrew word that means the same thing; never a loanword whose meaning you know from English or another language (קלויסטר is a cloister walkway in Hebrew, not a monastery, so it is no clue for מנזר).
- Clue the whole meaning, not a part, a kind or an example of it (not רעמה, בלורית for שיער).
- Never use the answer itself, a word containing it, or a word of the same root.
- No slashes, no niqqud, no quotation of the definition's long phrasing.

Set keep=false (and give a short reason) when the entry is not a good crossword answer:
- the article is about the title of a work (book, story, film, song), a company or brand, or a person, and the word has no common meaning that fits (in the categories of people and culture, a well-known person or work is fine);
- the answer as written only makes sense as such a title (for example it starts with the article ה because it is a title);
- the definition does not actually say what the word means;
- the subject is too obscure for a general-audience crossword: a village or small town abroad, a minor ancient site, a little-known person. Israeli towns, villages and kibbutzim are fine;
- the word is too obscure for a general-audience crossword.
Otherwise keep=true. Answer every entry.
